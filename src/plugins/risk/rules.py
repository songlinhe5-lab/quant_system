import logging
from abc import ABC, abstractmethod
from typing import Dict
from collections import OrderedDict

# 🌟 核心修复 1：适配最新架构，从业务领域事件库导入
from src.plugins.domain_events import OrderRequestEvent

logger = logging.getLogger("RiskRules")

# ==========================================
# 📦 1. 管线上下文 (Context)
# ==========================================
class OrderContext:
    """
    风控管线贯穿的上下文包裹
    🌟 核心修复 2：显式编写 __init__ 构造函数，彻底杜绝实例化传参崩溃
    """
    def __init__(
        self, 
        request: OrderRequestEvent, 
        cash: float, 
        total_assets: float, 
        positions: Dict[str, int], 
        lot_sizes: Dict[str, int], 
        current_time: float
    ):
        self.request = request
        self.cash = cash
        self.total_assets = total_assets
        self.positions = positions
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
        raise NotImplementedError

# ==========================================
# ⏱️ 3. 频次锁规则 (FrequencyLimitRule)
# ==========================================
class FrequencyLimitRule(BaseRiskRule):
    """防高频连发规则"""
    def __init__(self, cooldown_seconds: int = 60):
        self.cooldown = cooldown_seconds
        self.last_trade_times: Dict[str, float] = {}

    def evaluate(self, ctx: OrderContext):
        if ctx.is_rejected: return
        sym = ctx.request.symbol
        last_time = self.last_trade_times.get(sym, 0)
        
        if ctx.current_time - last_time < self.cooldown:
            ctx.reject(f"频率拦截: 距上次发单不足 {self.cooldown}秒")
        else:
            self.last_trade_times[sym] = ctx.current_time

# ==========================================
# 🧮 4. 资金配额与整手规整规则 (CapitalSizingRule)
# ==========================================
class CapitalSizingRule(BaseRiskRule):
    """仓位管理与智能修剪规则"""
    def evaluate(self, ctx: OrderContext):
        if ctx.is_rejected: return
        
        req = ctx.request
        sym = req.symbol
        action_str = req.action.name if hasattr(req.action, 'name') else str(req.action)
        price = req.current_price
        current_qty = ctx.positions.get(sym, 0)
        
        # 🌟 核心升级：智能跨市场手数嗅探
        # 优先使用动态注入的每手股数配置表，如果查不到，则执行智能嗅探兜底
        if sym in ctx.lot_sizes:
            lot_size = ctx.lot_sizes[sym]
        elif sym.startswith("US.") or sym.startswith("CRYPTO."):
            lot_size = 1  # 美股和加密货币，默认最小单位为 1
        else:
            lot_size = 100 # 港股/A股等，查不到配置则安全兜底为 100 股/手

        if action_str == "BUY":
            # 计算预期买入股数
            if hasattr(req, 'target_weight') and req.target_weight > 0:
                target_val = ctx.total_assets * req.target_weight
                max_shares = int(target_val / price)
            else:
                max_shares = getattr(req, 'quantity', 0)
                
            # 现金购买力约束
            max_affordable = int(ctx.cash / price)
            approved = min(max_shares, max_affordable)
            
            # 🌟 买入必须满足该市场的整手限制
            approved = (approved // lot_size) * lot_size
            
            if approved <= 0:
                ctx.reject(f"资金/手数拦截: 意向买入 {max_shares} 股，可用资金仅够 {max_affordable} 股，受整手约束({lot_size}股/手)后为 0")
            else:
                ctx.approved_shares = approved

        elif action_str == "SELL":
            req_qty = getattr(req, 'quantity', 0)
            
            # 🌟 智能截断逻辑：化解 AI 的数学幻觉！
            if req_qty > 0:
                approved = min(req_qty, current_qty)
                if req_qty > current_qty:
                    logger.info(f"💡 [智能修剪] AI指令试图卖出 {req_qty} 股，超出真实底仓 {current_qty} 股，已自动截断为清仓操作！")
            else:
                # 如果没有明确数量 (或者按 target_weight=0 平仓)，默认卖出全部底仓
                approved = current_qty

            # 🌟 豁免碎股限制：允许卖出不足一手的碎股，防止被永远困在账上
            if approved <= 0:
                ctx.reject(f"数量异常: 修正后可卖数量为 0")
            else:
                ctx.approved_shares = approved

# ==========================================
# 🛑 5. 防裸空与爆仓规则 (NakedShortRule)
# ==========================================
class NakedShortRule(BaseRiskRule):
    """防裸空与无底仓拦截"""
    def evaluate(self, ctx: OrderContext):
        if ctx.is_rejected: return
        action_str = ctx.request.action.name if hasattr(ctx.request.action, 'name') else str(ctx.request.action)
        
        if action_str == "SELL":
            current_qty = ctx.positions.get(ctx.request.symbol, 0)
            if current_qty <= 0:
                ctx.reject(f"裸空拦截: 数据库/缓存核实该标的真实底仓为 0 (可能处于T+1锁定或已平仓)")