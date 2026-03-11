"""
系统核心数据契约 (Core Domain Models)
遵循无状态、纯数据结构的原则。全系统事件总线通信的唯一合法载体。
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
import time
from typing import List, Optional, Dict, Any
from functools import cached_property
import uuid
import pandas as pd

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
        """
        拦截器：在实例化完成后自动触发。
        如果在 new 一个 Event 时没有传这三个参数，系统会自动为你补全。
        """
        # 1. 自动注入当前时间戳 (兼容物理世界的时间)
        if self.timestamp is None:
            self.timestamp = time.time()
        elif isinstance(self.timestamp, datetime):
            # 如果上游（如 context.now）传了一个 datetime 对象，强转为 float
            self.timestamp = self.timestamp.timestamp()
            
        # 2. 自动生成极客风的全局唯一 ID (例: ORD_1710000000000_a1b2)
        if self.event_id is None:
            # 取类名的前三个大写字母作为前缀 (如 OrderRequestEvent -> ORD)
            prefix = self.__class__.__name__[:3].upper()
            short_hash = uuid.uuid4().hex[:4]
            self.event_id = f"{prefix}_{int(self.timestamp * 1000)}_{short_hash}"
            
        # 3. 自动识别来源
        if self.source_plugin is None:
            self.source_plugin = "SystemBus"
    
    @property
    def datetime_str(self) -> str:
        """
        🚀 仅供人类阅读、打印日志或前端展示使用的只读属性 (动态计算)
        这样既保证了底层的极速，又满足了你 Debug 时的肉眼需求。
        """
        if self.timestamp is None:
            return "Unknown"
        return datetime.fromtimestamp(self.timestamp).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

@dataclass(kw_only=True)
class StockEntity:
    """
    核心领域模型：标的切片实体 (Stock Entity)
    描述：代表某个交易标的在特定时间点的绝对状态。
    """
    symbol: str                  # 标的代码，严格规范如 "HK.00700", "US.AAPL"
    price: float                 # 当前最新价 (Last Price)
    volume: int                  # 累计成交量或瞬时成交量
    timestamp: float
    
    # 💡 解决你日志中 "Unknown" 引擎显示问题的关键字段
    engine: str = "QuantEngine"  # 数据驱动源标识 (如 "FutuOpenD", "AKShare")
    
    # 扩展行情切片 (针对更丰富的数据源，设为 Optional 兼容不同接口)
    open_price: Optional[float] = None
    high_price: Optional[float] = None
    low_price: Optional[float] = None
    prev_close: Optional[float] = None  # 昨收价，常用于计算日内涨跌幅
    turnover: Optional[float] = None    # 累计成交额
    
    @property
    def datetime_str(self) -> str:
        """智能时间格式化：兼容 float 和 datetime 对象"""
        from datetime import datetime
        
        if self.timestamp is None:
            return "Unknown Time"
            
        # 🛡️ 1. 如果已经是 datetime 对象，直接格式化
        if isinstance(self.timestamp, datetime):
            return self.timestamp.strftime("%Y-%m-%d %H:%M:%S")
            
        # 🛡️ 2. 如果是 float 或 int 时间戳，先转换再格式化
        elif isinstance(self.timestamp, (int, float)):
            return datetime.fromtimestamp(self.timestamp).strftime("%Y-%m-%d %H:%M:%S")
            
        # 兜底返回
        return str(self.timestamp)

@dataclass(kw_only=True)
class TickEvent(BaseEvent):
    """
    事件信封：Tick 行情事件
    描述：将 StockEntity 封装进事件总线进行广播。
    """
    event_id: str = field(default_factory=lambda: f"TICK_{int(time.time()*1000)}")   
    source_plugin: str = "unknown"  # 发出该事件的插件名称
    entity: StockEntity             # 🌟 核心实体载荷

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
    # 🌟 核心新增：外部护照。默认是 None，发给富途并得到回执后，由 Broker 填入
    broker_order_id: Optional[str] = None

@dataclass(kw_only=True)
class FillEvent(BaseEvent):
    """成交回报事件 (由执行网关返回)"""
    account_id: str = ""
    order_id: str   
    symbol: str
    action: ActionType
    filled_quantity: int
    filled_price: float
    commission: float = 0.0
    
@dataclass
class AccountSyncEvent(BaseEvent):
    """资金账户绝对真理同步事件"""
    account_data: Dict[str, Any] # 包含 account_id, cash, total_assets 等
   
@dataclass 
class PositionSyncEvent(BaseEvent):
    """持仓绝对真理同步事件"""
    account_id: str
    positions: List[Dict[str, Any]] # 包含 symbol, qty, can_sell_qty 等
        
@dataclass
class PortfolioSnapshotEvent(BaseEvent):
    """资产净值快照事件：用于生成资金曲线"""    # 截屏时间戳
    total_assets: float      # 此时的总资产(现金+股票市值)
    cash: float              # 此时的可用现金
    positions_value: float   # 此时的股票持仓总市值
    # 🌟 新增这行，让快照事件可以携带持仓字典！
    positions: Dict[str, int] = field(default_factory=dict)
    hk_assets: float = 0.0
    us_assets: float = 0.0
    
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
    
# @dataclass
# class MarketHistoryEvent(BaseEvent):
#     """历史切片记忆恢复事件 (用于系统热机)"""
#     symbol: str
#     timeframe: str       # 例如: "5M", "1D"
#     closes: List[float]  # 纯净的收盘价数组
    
# ==========================================
# 🔌 状态机与生命周期事件
# ==========================================
class ConnectionStatus(Enum):
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    ERROR = "ERROR"

@dataclass
class ProviderStatusEvent(BaseEvent):
    """防盲飞机制：底层 Provider 状态广播"""
    provider_name: str
    status: ConnectionStatus
    message: str = ""

# ==========================================
# 📡 路由网关驱动事件 (策略向网关发出的请求)
# ==========================================
@dataclass
class SubscribeRequestEvent(BaseEvent):
    """策略请求订阅实时行情"""
    symbols: List[str]

@dataclass
class HistoryDataRequestEvent(BaseEvent):
    """策略冷启动请求拉取历史 K 线"""
    symbol: str
    timeframe: str = "1m"
    limit: int = 100

# ==========================================
# 📊 标准化数据载体事件 (Provider 向总线推送的数据)
# ==========================================
@dataclass
class MarketHistoryEvent(BaseEvent):
    """历史数据回拨事件"""
    symbol: str
    timeframe: str  # 🌟 必须加回来：标识这是 "1M", "5M" 还是 "1D"
    data: List[Dict[str, Any]]  # 或者使用 pd.DataFrame，视你底层特征引擎的喜好而定
    
    # ----------------------------------------------------
    # 🌟 魔法接口：专供 FeatureEngine 和策略使用的向量化视图
    # ----------------------------------------------------
    @cached_property
    def df(self) -> pd.DataFrame:
        """
        延迟计算 (Lazy Evaluation) 的 DataFrame 视图。
        只有当你的策略调用 event.df 时，它才会瞬间将字典转化为 DataFrame。
        @cached_property 保证了哪怕你调用 100 次，底层也只转换 1 次，极其节省性能。
        """
        df = pd.DataFrame(self.data)
        # 顺手做一下时间序列的标准化
        if 'timestamp' in df.columns:
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            # df.set_index('timestamp', inplace=True) # 根据你底层引擎的习惯决定是否设为索引
        return df
    
    @property
    def closes(self) -> List[float]:
        """
        🌟 架构师魔法：向下兼容的原生收盘价提取器。
        当你的旧策略调用 event.closes 时，它会实时从 data 中把 close 字段抽出来变成 List[float]。
        """
        # 假设底层 Parser 塞入字典时的键名是 'close'
        return [float(bar.get("close", 0.0)) for bar in self.data]
        
    @property
    def volumes(self) -> List[float]:
        """顺手给未来的 v0.2 特征引擎准备好成交量接口"""
        return [float(bar.get("volume", 0.0)) for bar in self.data]

@dataclass
class NewsEvent(BaseEvent):
    """非结构化新闻与情绪事件"""
    symbol: str
    title: str
    content: str
    source: str  # e.g., "FUTU", "AKSHARE"
    impact_level: str = "NORMAL"  # URGENT, NORMAL, LOW
    # 🌟 新增：新闻真实的物理发布时间 (Unix Timestamp Float)
    published_ts: float = 0.0
    
@dataclass
class OrderRequestEvent(BaseEvent):
    """
    [新增] 资金分配官 (Sizer) 发给 风控管线 (Risk) 的订单请求。
    包含了通过凯利公式计算出的“目标权重 (Target Weight)”。
    """
    symbol: str
    action: ActionType     # "BUY" 或 "SELL"
    target_weight: float   # 目标资金比例，如 0.15 代表动用总资金的 15%
    confidence: float      # 原始的 AI 置信度，供风控参考
    current_price: float   # 当前市场价格，用于风控计算具体股数