import logging
from abc import ABC, abstractmethod
from typing import Any, Dict
from datetime import datetime, timezone, timedelta

import pytz

from src.plugins.domain_events import OrderRequestEvent

logger = logging.getLogger("RiskRules")

# ==========================================
# 🧩 核心接口：统一抽象基类
# ==========================================
class BaseRule(ABC):
    """所有拦截规则的通用基类"""
    @abstractmethod
    def evaluate(self, ctx: Any) -> None:
        pass

# ==========================================
# 📦 上下文 1：前置与意向拦截上下文 (Strategy Layer)
# ==========================================
class PreFlightContext:
    """运行于 Strategy 内部的前中置上下文，轻量且极速"""
    def __init__(self, symbol: str, current_time: float, 
                 action: str | None = None, positions: Dict[str, int] | None = None):
        self.symbol = symbol
        self.current_time = current_time
        self.action = action
        self.positions = positions if positions is not None else {}
        
        self.is_rejected: bool = False
        self.reject_reason: str = ""

    def reject(self, reason: str):
        self.is_rejected = True
        self.reject_reason = reason

# ------------------------------------------
# 🛡️ 防线 1：前置唤醒规则 (Pre-Inference)
# ------------------------------------------
class MarketTimeRule(BaseRule):
    """交易时段拦截：不在盘中直接休眠大模型"""
    def evaluate(self, ctx: PreFlightContext) -> None:
        if ctx.is_rejected: return
        
        # 将传入的系统时间戳直接转换为美东时间 (America/New_York)
        ny_tz = pytz.timezone('America/New_York')
        now_ny = datetime.fromtimestamp(ctx.current_time, ny_tz)
        
        # 获取美东时间的星期几 (0: 周一, 6: 周日) 和小时分钟
        ny_weekday = now_ny.weekday()
        ny_hm = now_ny.hour * 100 + now_ny.minute
        
        if ctx.symbol.startswith("US."):
            # 1. 周末拦截 (美东时间周六全天、周日全天)
            if ny_weekday == 5 or ny_weekday == 6:
                ctx.reject(f"美股周末休市 (美东时间 {now_ny.strftime('%Y-%m-%d %H:%M')})")
                return
                
            # 2. 盘外拦截 (美东时间 09:30 前，或 16:00 后)
            # 常规交易时段: 09:30 - 16:00
            is_us_open = (930 <= ny_hm < 1600)
            
            if not is_us_open:
                ctx.reject(f"美股非交易时段 (美东时间 {now_ny.strftime('%Y-%m-%d %H:%M')})")
                return
                
        elif ctx.symbol.startswith("HK."):
            # 港股判定保持北京时间即可 (因为没有夏令时烦恼)
            bj_tz = pytz.timezone('Asia/Shanghai')
            now_bj = datetime.fromtimestamp(ctx.current_time, bj_tz)
            bj_weekday = now_bj.weekday()
            bj_hm = now_bj.hour * 100 + now_bj.minute
            
            if bj_weekday >= 5: 
                ctx.reject("港股周末休市")
                return
                
            is_hk_open = (930 <= bj_hm <= 1200) or (1300 <= bj_hm <= 1600)
            if not is_hk_open:
                ctx.reject(f"港股非交易时段 (北京时间 {now_bj.strftime('%H:%M')})")

class MeetingCooldownRule(BaseRule):
    """AI内阁会议冷却拦截：防 Token 燃烧"""
    def __init__(self, meeting_cooldown: float, last_meeting_times: Dict[str, float]):
        self.cooldown = meeting_cooldown
        self.last_meeting_times = last_meeting_times

    def evaluate(self, ctx: PreFlightContext) -> None:
        if ctx.is_rejected: return
        last_time = self.last_meeting_times.get(ctx.symbol, 0.0)
        if ctx.current_time - last_time < self.cooldown:
            ctx.reject("大模型会议冷却中")

# ------------------------------------------
# 🛡️ 防线 2：意向信号规则 (Pre-Signal)
# ------------------------------------------
class SignalCooldownRule(BaseRule):
    """交易信号发射冷却"""
    def __init__(self, signal_cooldown: float, last_signal_times: Dict[str, float]):
        self.cooldown = signal_cooldown
        self.last_signal_times = last_signal_times

    def evaluate(self, ctx: PreFlightContext) -> None:
        if ctx.is_rejected: return
        last_time = self.last_signal_times.get(ctx.symbol, 0.0)
        if ctx.current_time - last_time < self.cooldown:
            ctx.reject(f"策略发射冷却期 (仅距 {int(ctx.current_time - last_time)}s)")

class LogicPositionRule(BaseRule):
    """基于逻辑持仓的 AI 意图修正与拦截"""
    def __init__(self, max_position_limit: int):
        self.max_limit = max_position_limit

    def evaluate(self, ctx: PreFlightContext) -> None:
        if ctx.is_rejected or not ctx.action: return
        current_pos = ctx.positions.get(ctx.symbol, 0)
        
        if ctx.action == "BUY" and current_pos >= self.max_limit:
            ctx.reject(f"已达目标上限仓位 ({current_pos})，阻断 BUY")
        elif ctx.action == "SELL" and current_pos <= 0:
            ctx.reject("内存核实底仓为 0，阻断 SELL (防无意义发单)")

# ==========================================
# 📦 上下文 2：后置物理拦截上下文 (Execution Layer)
# ==========================================
class OrderContext:
    """运行于 RiskPipeline 的绝对物理上下文"""
    def __init__(self, request: OrderRequestEvent, cash: float, total_assets: float, 
                 positions: Dict[str, float], lot_sizes: Dict[str, int], current_time: float,
                 daily_pnl_pct: float = 0.0, portfolio_var: float = 0.0,
                 cpu_usage: float = 0.0, ram_usage: float = 0.0, api_latency: float = 0.0):
        self.request = request
        self.cash = cash
        self.total_assets = total_assets
        self.positions = positions
        self.lot_sizes = lot_sizes
        self.current_time = current_time
        self.approved_shares: float = 0
        self.is_rejected: bool = False
        self.reject_reason: str = ""
        self.daily_pnl_pct = daily_pnl_pct # 🌟 新增：今日累计盈亏比
        self.portfolio_var = portfolio_var # 🌟 新增：当前组合 VaR 值        # 🌟 挂载遥测指标
        self.cpu_usage = cpu_usage
        self.ram_usage = ram_usage
        self.api_latency = api_latency

    def reject(self, reason: str):
        self.is_rejected = True
        self.reject_reason = reason
        
# ==========================================
# 🛡️ 高阶防护锁 (4.2 核心实现)
# ==========================================

class SystemHealthRule(BaseRule):
    """
    [高阶防线] 硬件与网络健康度物理熔断 (OOM & Lag Kill Switch)
    防止在内存泄漏或极高延迟的情况下下发导致严重滑点的过时订单。
    """
    def __init__(self, max_ram_pct: float = 90.0, max_latency_sec: float = 2.0):
        self.max_ram = max_ram_pct
        self.max_latency = max_latency_sec

    def evaluate(self, ctx: OrderContext) -> None:
        if ctx.is_rejected: return
        
        action = ctx.request.action.name if hasattr(ctx.request.action, 'name') else str(ctx.request.action)
        # 硬件熔断只拦截开仓，允许平仓止损撤退
        if action == "BUY":
            if ctx.ram_usage > self.max_ram:
                ctx.reject(f"🚨 [OOM 熔断] 内存使用率 ({ctx.ram_usage:.1f}%) 超过危险阈值 ({self.max_ram}%)，禁止开仓")
            elif ctx.api_latency > self.max_latency:
                ctx.reject(f"🚨 [网络熔断] API 延迟 ({ctx.api_latency*1000:.0f}ms) 超过危险阈值 ({self.max_latency*1000}ms)，禁止开仓")

class DailyDrawdownKillSwitchRule(BaseRule):
    """[高阶防线] 单日最大回撤熔断 (拔网线机制)"""
    def __init__(self, max_drawdown_limit: float = -0.05):
        self.limit = max_drawdown_limit

    def evaluate(self, ctx: OrderContext) -> None:
        if ctx.is_rejected: return
        action = ctx.request.action.name if hasattr(ctx.request.action, 'name') else str(ctx.request.action)
        # 今日净值回撤超标时，只许平仓，禁止开仓
        if action == "BUY" and ctx.daily_pnl_pct <= self.limit:
            ctx.reject(f"🚨 [拔网线熔断] 今日累计回撤 ({ctx.daily_pnl_pct*100:.2f}%) 触发系统级熔断阈值")

class VaRBasedRiskRule(BaseRule):
    """[高阶防线] VaR 风险价值拦截"""
    def __init__(self, var_limit_ratio: float = 0.10):
        self.var_limit = var_limit_ratio

    def evaluate(self, ctx: OrderContext) -> None:
        if ctx.is_rejected: return
        action = ctx.request.action.name if hasattr(ctx.request.action, 'name') else str(ctx.request.action)
        if action == "BUY":
            current_var_ratio = ctx.portfolio_var / ctx.total_assets if ctx.total_assets > 0 else 0
            if current_var_ratio > self.var_limit:
                ctx.reject(f"⚠️ [VaR 预警] 当前组合 VaR 占比 ({current_var_ratio*100:.2f}%) 过高")

class SymbolConcentrationRule(BaseRule):
    """[高阶防线] 单一标的极值仓位锁 (Position Sizing)"""
    def __init__(self, max_weight: float = 0.25):
        self.max_weight = max_weight

    def evaluate(self, ctx: OrderContext) -> None:
        if ctx.is_rejected: return
        action = ctx.request.action.name if hasattr(ctx.request.action, 'name') else str(ctx.request.action)
        if action == "BUY":
            symbol = ctx.request.symbol
            price = ctx.request.current_price
            current_qty = ctx.positions.get(symbol, 0)
            new_val = (current_qty + ctx.request.quantity) * price
            new_weight = new_val / ctx.total_assets if ctx.total_assets > 0 else 0
            if new_weight > self.max_weight:
                ctx.reject(f"🛑 [仓位锁] {symbol} 预估权重 ({new_weight*100:.1f}%) 超过单一标的极值限制")

# ------------------------------------------
# 🛡️ 防线 3：物理执行风控 (Post-Flight)
# ------------------------------------------
class FrequencyLimitRule(BaseRule):
    """底层券商频率限制防线"""
    def __init__(self, cooldown_seconds: int = 60):
        self.cooldown = cooldown_seconds
        self.last_trade_times: Dict[str, float] = {}

    def evaluate(self, ctx: OrderContext) -> None:
        if ctx.is_rejected: return
        sym = ctx.request.symbol
        last_time = self.last_trade_times.get(sym, 0)
        if ctx.current_time - last_time < self.cooldown:
            ctx.reject(f"物理频率拦截: 距上次发单不足 {self.cooldown}秒")
        else:
            self.last_trade_times[sym] = ctx.current_time

class CapitalSizingRule(BaseRule):
    """真金白银检验与券商碎股规则"""
    def evaluate(self, ctx: OrderContext) -> None:
        if ctx.is_rejected: return
        req, sym = ctx.request, ctx.request.symbol
        action_str = req.action.name if hasattr(req.action, 'name') else str(req.action)
        
        lot_size = ctx.lot_sizes.get(sym, 1 if sym.startswith("US.") else 100)

        if action_str == "BUY":
            max_shares = getattr(req, 'quantity', 0)
            if hasattr(req, 'target_weight') and req.target_weight > 0:
                max_shares = int((ctx.total_assets * req.target_weight) / req.current_price)
                
            max_affordable = int(ctx.cash / req.current_price)
            approved = (min(max_shares, max_affordable) // lot_size) * lot_size
            
            if approved <= 0:
                ctx.reject(f"资金/手数拦截: 可用资金不足以购买一手({lot_size}股)")
            else:
                ctx.approved_shares = approved

        elif action_str == "SELL":
            req_qty = getattr(req, 'quantity', 0)
            current_qty = ctx.positions.get(sym, 0)
            approved = min(req_qty, current_qty) if req_qty > 0 else current_qty
            
            if approved <= 0:
                ctx.reject("数量异常: 修正后可卖数量为 0")
            else:
                ctx.approved_shares = approved

class NakedShortRule(BaseRule):
    """防底层真实物理裸空"""
    def evaluate(self, ctx: OrderContext) -> None:
        if ctx.is_rejected: return
        action_str = ctx.request.action.name if hasattr(ctx.request.action, 'name') else str(ctx.request.action)
        if action_str == "SELL" and ctx.positions.get(ctx.request.symbol, 0) <= 0:
            ctx.reject("裸空拦截: 券商反馈当前真实底仓为 0")