"""
系统核心数据契约 (Core Domain Models)
遵循无状态、纯数据结构的原则。全系统事件总线通信的唯一合法载体。
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Optional, Dict, Any

# ==========================================
# 1. 核心枚举 (Enums)
# ==========================================
class ActionType(Enum):
    BUY = auto()
    SELL = auto()

class OrderState(Enum):
    PENDING = auto()    # 待风控审核
    SUBMITTED = auto()  # 已提交券商
    FILLED = auto()     # 已完全成交
    CANCELED = auto()   # 已撤销/拒绝
    FAILED = auto()     # 执行异常

# ==========================================
# 2. 基础实体 (Entities)
# ==========================================
@dataclass(kw_only=True)
class StockEntity:
    """标准化的股票标的信息"""
    symbol: str
    price: float
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    volume: Optional[int] = None
    # 用于存放 AI 提取的情绪分数或其他非结构化指标
    extended_metrics: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

# ==========================================
# 3. 事件载体 (Events) - EventBus 的流通物
# ==========================================
@dataclass
class BaseEvent:
    """所有事件的基类，强制溯源"""
    event_id: str  # 推荐使用 UUIDv4
    timestamp: datetime = field(default_factory=datetime.now)
    source_plugin: str = "unknown" # 记录是哪个插件发出的事件

@dataclass(kw_only=True)
class TickEvent(BaseEvent):
    """行情更新事件"""
    entity: StockEntity

@dataclass(kw_only=True)
class SignalEvent(BaseEvent):
    """交易信号事件 (由策略或 AI Agent 产生)"""
    symbol: str
    action: ActionType
    suggested_quantity: int
    target_price: Optional[float] = None  # 预期价格
    confidence_score: float = 1.0         # AI 或策略的信心指数 (0-1)
    rationale: str = ""                   # 必填：产生该信号的逻辑依据/AI的Prompt推导

@dataclass(kw_only=True)
class OrderEvent(BaseEvent):
    """真实订单事件 (经风控审核后产生)"""
    signal_id: str  # 对应触发此订单的 SignalEvent ID，保证血缘追溯
    symbol: str
    action: ActionType
    quantity: int
    state: OrderState = OrderState.PENDING

@dataclass(kw_only=True)
class FillEvent(BaseEvent):
    """成交回报事件 (由执行网关返回)"""
    order_id: str   # 对应券商的真实订单ID
    symbol: str
    action: ActionType
    filled_quantity: int
    filled_price: float
    commission: float = 0.0 # 摩擦成本

@dataclass(kw_only=True)
class EmergencyHaltEvent(BaseEvent):
    """最高优：系统物理熔断事件"""
    reason: str
    level: str = "CRITICAL"