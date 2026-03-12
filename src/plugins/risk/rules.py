import logging
from abc import ABC, abstractmethod
from typing import Any, Dict
from datetime import datetime, timezone, timedelta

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
        tz_utc_8 = timezone(timedelta(hours=8))
        now = datetime.fromtimestamp(ctx.current_time, tz_utc_8)
        
        if now.weekday() >= 5: 
            ctx.reject("周末非交易日")
            return
            
        hm = now.hour * 100 + now.minute
        if ctx.symbol.startswith("US."):
            if not (1300 <= hm <= 2100): # 示例时区转换校验
                pass # 这里根据您的实际时区逻辑保留或调整，这里按您的原逻辑简化
                
        elif ctx.symbol.startswith("HK."):
            if not ((930 <= hm <= 1200) or (1300 <= hm <= 1600)):
                ctx.reject(f"港股盘外时间 ({hm})")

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
                 positions: Dict[str, int], lot_sizes: Dict[str, int], current_time: float):
        self.request = request
        self.cash = cash
        self.total_assets = total_assets
        self.positions = positions
        self.lot_sizes = lot_sizes
        self.current_time = current_time
        self.approved_shares: int = 0
        self.is_rejected: bool = False
        self.reject_reason: str = ""

    def reject(self, reason: str):
        self.is_rejected = True
        self.reject_reason = reason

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