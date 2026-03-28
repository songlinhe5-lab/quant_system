"""
系统核心数据契约 (Core Domain Models)
遵循无状态、纯数据结构的原则。极其稳定，仅包含底层引擎和资金状态运转所需的基础实体。
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
import time
from typing import List, Optional, Dict, Any
import uuid

# ==========================================
# 核心枚举定义
# ==========================================

class ActionType(Enum):
    """交易方向"""
    BUY = auto()
    SELL = auto()

class OrderState(Enum):
    """订单微观状态机 (Order Lifecycle)"""
    PENDING = auto()   # 待处理 (刚生成，未发往券商)
    SUBMITTED = auto() # 已提交 (券商已受理)
    PARTIAL = auto()   # 部分成交 (TWAP/VWAP 算法核心依赖)
    FILLED = auto()    # 全部成交
    CANCELLED = auto() # 已撤单 (含主动撤单与部成撤单)
    REJECTED = auto()  # 被拒 (券商风控拦截，如资金不足)
    FAILED = auto()    # 物理失败 (网络或接口异常)

# ==========================================
# 基础事件与实体定义 (kw_only=True 解决继承冲突)
# ==========================================

@dataclass(kw_only=True)
class BaseEvent:
    """所有事件的基类，强制血缘追踪"""
    event_id: Optional[str] = None
    timestamp: Optional[float] = None
    source_plugin: Optional[str] = None
    
    def __post_init__(self):
        # 1. 自动注入当前时间戳 (兼容物理世界的时间)
        if self.timestamp is None:
            self.timestamp = time.time()
        elif isinstance(self.timestamp, datetime):
            self.timestamp = self.timestamp.timestamp()
            
        # 2. 自动生成极客风的全局唯一 ID
        if self.event_id is None:
            prefix = self.__class__.__name__[:3].upper()
            short_hash = uuid.uuid4().hex[:4]
            self.event_id = f"{prefix}_{int(self.timestamp * 1000)}_{short_hash}"
            
        # 3. 自动识别来源
        if self.source_plugin is None:
            self.source_plugin = "SystemBus"
    
    @property
    def datetime_str(self) -> str:
        if self.timestamp is None:
            return "Unknown"
        return datetime.fromtimestamp(self.timestamp).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

@dataclass(kw_only=True)
class StockEntity:
    """
    核心领域模型：标的切片实体 (Stock Entity)
    """
    symbol: str                  
    price: float                 
    volume: float                  
    timestamp: float
    
    engine: str = "QuantEngine"  
    
    open_price: Optional[float] = None
    high_price: Optional[float] = None
    low_price: Optional[float] = None
    prev_close: Optional[float] = None  
    turnover: Optional[float] = None    
    
    @property
    def datetime_str(self) -> str:
        from datetime import datetime
        if self.timestamp is None: return "Unknown Time"
        if isinstance(self.timestamp, datetime):
            return self.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(self.timestamp, (int, float)):
            return datetime.fromtimestamp(self.timestamp).strftime("%Y-%m-%d %H:%M:%S")
        return str(self.timestamp)

# ==========================================
# 核心交易与行情事件
# ==========================================

@dataclass(kw_only=True)
class TickEvent(BaseEvent):
    event_id: str = field(default_factory=lambda: f"TICK_{int(time.time()*1000)}")   
    source_plugin: str = "unknown"  
    entity: StockEntity             

@dataclass(kw_only=True)
class SignalEvent(BaseEvent):
    symbol: str
    action: ActionType
    suggested_quantity: float
    target_price: Optional[float] = None  
    confidence_score: float = 1.0         
    rationale: str = ""                   
    price: float = 0.0  
    order_type: str = "MARKET"  # 新增字段：订单类型
    limit_price: float = 0.0  # 新增字段：限价单价格
    algo_name: str = "NONE"
    algo_duration: int = 0  # 新增字段：算法执行时长（秒）

@dataclass(kw_only=True)
class OrderEvent(BaseEvent):
    """交易意图：风控管线审核通过后，发往券商的报单请求"""
    signal_id: str  
    symbol: str
    action: ActionType
    quantity: float
    state: OrderState = OrderState.PENDING
    price: float = 0.0  
    broker_order_id: Optional[str] = None
    order_type: str = "MARKET"
    # 🌟 新增：透传算法标识，供 SOR 路由引擎接管
    algo_name: str = "NONE"
    algo_duration: int = 0  # 新增字段：算法执行时长（秒）
    parent_order_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
@dataclass
class RoutedOrderEvent(OrderEvent):
    """
    🧊 路由后物理订单 (Routed Order Event)
    经过 SOR (智能订单路由) 引擎处理，带有明确 Maker/Taker 策略的最终订单。
    FutuBroker 现在只认这个事件，不再直接消费未经加工的 OrderEvent。
    """
    pass

@dataclass
class CancelOrderEvent(BaseEvent):
    """
    🛑 撤单请求事件 (Cancel Order Event)
    用于 SOR 引擎超时追价时的撤单指令。
    """    
    symbol: str
    order_id: str
    market: str = "US"  # HK 或 US
    
@dataclass(kw_only=True)
class OrderUpdateEvent(BaseEvent):
    """订单生命周期脉搏：券商底层推送的订单状态变更"""
    account_id: str
    order_id: str
    symbol: str
    action: ActionType
    state: OrderState
    filled_quantity: float
    total_quantity: float
    order_price: float = 0.0  # 挂单时的参考价格，用于解冻资金计算
    avg_price: float = 0.0    # 当前成交均价
    message: str = ""

@dataclass(kw_only=True)
class FillEvent(BaseEvent):
    """物理交割发票：真实发生的资产流转凭证"""
    account_id: str = ""
    order_id: str   
    symbol: str
    action: ActionType
    filled_quantity: float
    filled_price: float
    commission: float = 0.0
         
    signal_id: str = ""            # 携带最初始的大模型决策 event_id
    pnl_percentage: float = 0.0    # 记录这笔交易的盈亏比 (开仓为0，平仓才有值)
    
# ==========================================
# 状态同步与资产事件 (State)
# ==========================================

@dataclass
class AccountSyncEvent(BaseEvent):
    account_data: Dict[str, Any] 
   
@dataclass 
class PositionSyncEvent(BaseEvent):
    account_id: str
    positions: List[Dict[str, Any]] 
        

# ==========================================
# 系统与状态机事件
# ==========================================

class ConnectionStatus(Enum):
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    ERROR = "ERROR"

@dataclass
class ProviderStatusEvent(BaseEvent):
    provider_name: str
    status: ConnectionStatus
    message: str = ""
    
@dataclass(kw_only=True)
class AIDecisionEvent(BaseEvent):
    """AI 决策记忆事件（海马体专属）"""
    symbol: str               # 交易标的 (如 "US.AAPL")
    action: str               # 决策方向 (如 "BUY", "SELL", "HOLD")
    confidence: float         # 决策置信度 (如 85.0)
    original_reasoning: str   # AI 原生输出的推理逻辑 (原生中文/英文)
    features_json: str        # 决策瞬间的量价特征与上下文环境 (JSON字符串)