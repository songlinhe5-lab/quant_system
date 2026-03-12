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
    volume: int                  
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
    suggested_quantity: int
    target_price: Optional[float] = None  
    confidence_score: float = 1.0         
    rationale: str = ""                   
    price: float = 0.0  

@dataclass(kw_only=True)
class OrderEvent(BaseEvent):
    signal_id: str  
    symbol: str
    action: ActionType
    quantity: int
    state: OrderState = OrderState.PENDING
    price: float = 0.0  
    broker_order_id: Optional[str] = None

@dataclass(kw_only=True)
class FillEvent(BaseEvent):
    account_id: str = ""
    order_id: str   
    symbol: str
    action: ActionType
    filled_quantity: int
    filled_price: float
    commission: float = 0.0
    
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
        
@dataclass
class PortfolioSnapshotEvent(BaseEvent):
    total_assets: float      
    cash: float              
    positions_value: float   
    positions: Dict[str, int] = field(default_factory=dict)
    hk_assets: float = 0.0
    us_assets: float = 0.0
    
@dataclass
class ActiveOrdersSyncEvent(BaseEvent):
    active_orders: List[Dict[str, Any]] 

# ==========================================
# 系统与状态机事件
# ==========================================

@dataclass
class NotificationEvent(BaseEvent):
    msg_type: str            
    title: str               
    content: str             
    image_path: str = ""   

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