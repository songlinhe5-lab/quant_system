"""
系统核心数据契约 (Core Domain Models)
遵循无状态、纯数据结构的原则。全系统事件总线通信的唯一合法载体。
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import List, Optional, Dict, Any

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
class AccountSyncEvent(BaseEvent):
    """账户绝对同步事件：携带券商端的真实资金与持仓"""
    cash: float              # 真实可用现金
    market_val: float        # 真实持仓市值
    total_assets: float      # 真实总资产
    positions: Dict[str, int] # 真实持仓字典，格式: {"HK.00700": 100, "HK.03690": 200}
    
@dataclass
class PortfolioSnapshotEvent(BaseEvent):
    """资产净值快照事件：用于生成资金曲线"""    # 截屏时间戳
    total_assets: float      # 此时的总资产(现金+股票市值)
    cash: float              # 此时的可用现金
    positions_value: float   # 此时的股票持仓总市值
    
@dataclass
class ActiveOrdersSyncEvent(BaseEvent):
    """活跃挂单绝对同步事件：携带券商端真实存在的未成交订单"""
    active_orders: List[Dict[str, Any]] # 包含孤儿订单的详细信
    
@dataclass
class NotificationEvent(BaseEvent):
    """全局移动端推送事件"""
    msg_type: str            # 'text' 或 'markdown'
    title: str               # 消息标题
    content: str             # 消息正文
    image_path: str = ""   # 可选：需要推送的本地图片路
    
@dataclass
class MarketHistoryEvent(BaseEvent):
    """历史切片记忆恢复事件 (用于系统热机)"""
    symbol: str
    timeframe: str       # 例如: "5M", "1D"
    closes: List[float]  # 纯净的收盘价数组