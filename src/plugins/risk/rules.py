import logging
from abc import ABC, abstractmethod
from typing import Dict
from collections import OrderedDict

from src.core.models import OrderRequestEvent

logger = logging.getLogger("RiskRules")

# ==========================================
# 📦 1. 管线上下文 (Context)
# ==========================================
class OrderContext:
    """贯穿风控流水线的订单上下文实体"""
    def __init__(self, request: OrderRequestEvent, cash: float, total_assets: float, positions: Dict[str, int], lot_sizes: Dict[str, int], current_time: float):
        self.request = request
        self.cash = cash
        self.total_assets = total_assets
        self.positions = positions
        
        # 💡 动态注入的每手股数表
        self.lot_sizes = lot_sizes
        self.current_time = current_time
        
        # 结果状态 (由各个 Rule 在管线中修改)
        self.approved_shares: int = 0
        self.is_rejected: bool = False
        self.reject_reason: str = ""

    def reject(self, reason: str):
        self.is_rejected = True
        self.reject_reason = reason

# ==========================================
# 🧩 2. 抽象基类 (BaseRiskRule)
# ==========================================
class BaseRiskRule(ABC):
    """
    风控规则抽象基类 (Duck Typing / Interface)
    任何风控规则都必须实现 evaluate 方法，并通过操作 OrderContext 来决定订单命运。
    """
    @abstractmethod
    def evaluate(self, ctx: OrderContext) -> None:
        pass

# ==========================================
# ⏱️ 3. 频次锁规则 (FrequencyLimitRule)
# ==========================================
class FrequencyLimitRule(BaseRiskRule):
    def __init__(self, cooldown_seconds: int = 60):
        self.cooldown_seconds = cooldown_seconds
        self.last_trade_time: OrderedDict[str, float] = OrderedDict()

    def evaluate(self, ctx: OrderContext) -> None:
        symbol = ctx.request.symbol
        last_time = self.last_trade_time.get(symbol, 0)
        
        if ctx.current_time - last_time < self.cooldown_seconds:
            ctx.reject(f"触发 {self.cooldown_seconds}s 冷却锁，拒绝高频连击")
            return
            
        if symbol in self.last_trade_time:
            del self.last_trade_time[symbol]
        self.last_trade_time[symbol] = ctx.current_time
        
        if len(self.last_trade_time) > 1000:
            self.last_trade_time.popitem(last=False)

# ==========================================
# 🧮 4. 资金配额与整手规整规则 (CapitalSizingRule)
# ==========================================
class CapitalSizingRule(BaseRiskRule):
    def evaluate(self, ctx: OrderContext) -> None:
        req = ctx.request
        if req.current_price <= 0:
            ctx.reject(f"标的 {req.symbol} 当前价格异常 ({req.current_price})")
            return
            
        # 理论应买市值
        target_value = ctx.total_assets * req.target_weight
        raw_shares = target_value / req.current_price
        
        # 🌟 核心升级：智能跨市场手数嗅探
        if req.symbol.startswith("US.") or req.symbol.startswith("CRYPTO."):
            lot_size = 1  # 美股和加密货币，默认最小单位为 1
        else:
            # 港股/A股等，去配置表里查，查不到兜底 100
            lot_size = ctx.lot_sizes.get(req.symbol, 100)
        
        # 强行向下取整为合法的整手倍数
        actual_shares = int(raw_shares // lot_size) * lot_size
        
        if actual_shares <= 0:
            ctx.reject(f"分配资金不足以买入最小单位(1手={lot_size}股)")
            return
            
        # 资金耗尽时的降级保护
        if req.action == "BUY":
            estimated_cost = actual_shares * req.current_price
            if estimated_cost > ctx.cash:
                max_affordable = int((ctx.cash / req.current_price) // lot_size) * lot_size
                if max_affordable <= 0:
                    ctx.reject(f"现金耗尽，连 1 手也买不起 (余额: ${ctx.cash:,.2f})")
                    return
                logger.info(f"🛡️ [资金降级] {req.symbol} 原计划买入 {actual_shares} 股，因现金限制降级为 {max_affordable} 股")
                actual_shares = max_affordable
                
        ctx.approved_shares = actual_shares

# ==========================================
# 🛑 5. 防裸空与爆仓规则 (NakedShortRule)
# ==========================================
class NakedShortRule(BaseRiskRule):
    def evaluate(self, ctx: OrderContext) -> None:
        req = ctx.request
        if req.action == "SELL":
            current_pos = ctx.positions.get(req.symbol, 0)
            if current_pos <= 0:
                ctx.reject(f"当前无持仓，系统严禁裸卖空")
                return
                
            if ctx.approved_shares > current_pos:
                logger.info(f"🛡️ [防透支拦截] {req.symbol} 计划卖出 {ctx.approved_shares} 股，已强行截断为全仓 {current_pos} 股")
                ctx.approved_shares = current_pos