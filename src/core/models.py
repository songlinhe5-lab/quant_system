"""
系统核心数据契约 (Core Domain Models)
遵循无状态、纯数据结构的原则。全系统事件总线通信的唯一合法载体。
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from time import time
from typing import List, Optional, Dict, Any
from functools import cached_property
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
    event_id: str 
    timestamp: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    source_plugin: str = "unknown"
    
    @property
    def dt(self) -> datetime:
        """
        🌟 架构师魔法：业务计算层视图。
        当策略需要算时间差 (如: news.dt - current_time > timedelta(hours=1)) 时调用。
        """
        try:
            # 假设 AKShare 返回的时间字符串比较规整
            return datetime.strptime(self.timestamp, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            # 兼容其他可能的日期格式或退化处理
            from dateutil.parser import parse
            return parse(self.timestamp)

@dataclass(kw_only=True)
class StockEntity:
    """
    核心领域模型：标的切片实体 (Stock Entity)
    描述：代表某个交易标的在特定时间点的绝对状态。
    """
    symbol: str                  # 标的代码，严格规范如 "HK.00700", "US.AAPL"
    price: float                 # 当前最新价 (Last Price)
    volume: int                  # 累计成交量或瞬时成交量
    timestamp: str               # 标准时间戳字符串，如 "2026-03-09 09:30:00"
    
    # 💡 解决你日志中 "Unknown" 引擎显示问题的关键字段
    engine: str = "QuantEngine"  # 数据驱动源标识 (如 "FutuOpenD", "AKShare")
    
    # 扩展行情切片 (针对更丰富的数据源，设为 Optional 兼容不同接口)
    open_price: Optional[float] = None
    high_price: Optional[float] = None
    low_price: Optional[float] = None
    prev_close: Optional[float] = None  # 昨收价，常用于计算日内涨跌幅
    turnover: Optional[float] = None    # 累计成交额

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