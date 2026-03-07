"""
系统核心数据契约 (Core Domain Models)
遵循无状态、纯数据结构的原则。全系统事件总线通信的唯一合法载体。
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Optional, Dict, Any

# ==========================================
# 核心枚举定义
# ==========================================

class ActionType(Enum):
    """交易方向"""
    BUY = auto()
    SELL = auto()

class OrderState(Enum):
    """订单状态"""
    PENDING = auto()   # 待处理
    SUBMITTED = auto() # 已提交报单
    FILLED = auto()    # 全部成交
    PARTIAL = auto()   # 部分成交
    CANCELLED = auto() # 已撤单
    FAILED = auto()    # 失败

# ==========================================
# 基础事件与实体定义 (kw_only=True 解决继承冲突)
# ==========================================

@dataclass(kw_only=True)
class BaseEvent:
    """所有事件的基类，强制血缘追踪"""
    event_id: str 
    timestamp: datetime = field(default_factory=datetime.now)
    source_plugin: str = "unknown"

@dataclass
class StockEntity:
    """标准股票数据实体"""
    symbol: str
    price: float
    volume: Optional[int] = None
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    timestamp: Optional[datetime] = None

@dataclass(kw_only=True)
class TickEvent(BaseEvent):
    """行情更新事件"""
    entity: StockEntity

@dataclass(kw_only=True)
class SignalEvent(BaseEvent):
    """交易信号事件 (由策略或 AI 产生)"""
    symbol: str
    action: ActionType
    suggested_quantity: int
    target_price: Optional[float] = None  
    confidence_score: float = 1.0         
    rationale: str = ""                  
    price: float = 0.0  # 👈 新增：记录发出信号时的当时的触发价格 

@dataclass(kw_only=True)
class OrderEvent(BaseEvent):
    """真实订单事件 (经风控审核后产生)"""
    signal_id: str  
    symbol: str
    action: ActionType
    quantity: int
    state: OrderState = OrderState.PENDING
    price: float = 0.0  # 👈 新增：让订单携带这个价格去券商

@dataclass(kw_only=True)
class FillEvent(BaseEvent):
    """成交回报事件 (由执行网关返回)"""
    order_id: str   
    symbol: str
    action: ActionType
    filled_quantity: int
    filled_price: float
    commission: float = 0.0
    
@dataclass
class AccountSyncEvent:
    """账户绝对同步事件：携带券商端的真实资金与持仓"""
    event_id: str
    source_plugin: str
    cash: float              # 真实可用现金
    market_val: float        # 真实持仓市值
    total_assets: float      # 真实总资产
    positions: Dict[str, int] # 真实持仓字典，格式: {"HK.00700": 100, "HK.03690": 200}