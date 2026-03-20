"""
业务领域与扩展事件契约 (Domain & Plugin Events)
包含特定插件交互、路由请求、RPC通信、数据回放等业务级事件。
"""
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from functools import cached_property
import pandas as pd

# 引入核心层的基类与枚举
from src.core.models import BaseEvent, ActionType, OrderEvent

# ==========================================
# 📡 路由与数据请求事件 (业务级事件)
# ==========================================

@dataclass
class SubscribeRequestEvent(BaseEvent):
    """策略请求订阅实时行情，或索取系统状态"""
    symbols: List[str]

@dataclass
class HistoryDataRequestEvent(BaseEvent):
    """策略冷启动请求拉取历史 K 线"""
    symbol: str
    timeframe: str = "1m"
    limit: int = 100

@dataclass
class MarketHistoryEvent(BaseEvent):
    """历史数据回拨事件"""
    symbol: str
    timeframe: str  
    data: List[Dict[str, Any]]  
    
    @cached_property
    def df(self) -> pd.DataFrame:
        df = pd.DataFrame(self.data)
        if 'timestamp' in df.columns:
            df['timestamp'] = pd.to_datetime(df['timestamp'])
        return df
    
    @property
    def closes(self) -> List[float]:
        return [float(bar.get("close", 0.0)) for bar in self.data]
        
    @property
    def volumes(self) -> List[float]:
        return [float(bar.get("volume", 0.0)) for bar in self.data]
    
@dataclass
class PortfolioSnapshotEvent(BaseEvent):
    total_assets: float      
    cash: float              
    positions_value: float   
    positions: Dict[str, int] = field(default_factory=dict)
    hk_assets: float = 0.0
    us_assets: float = 0.0 

# ==========================================
# 🌟 微服务 RPC 专属事件 (Event-based RPC)
# ==========================================

@dataclass(kw_only=True)
class MemoryQueryRequestEvent(BaseEvent):
    """
    基于事件的 RPC 请求：业务组件向总线请求查询历史数据
    """
    correlation_id: str
    query_type: str  # 例如: "RAG_LESSONS"

@dataclass(kw_only=True)
class MemoryQueryResponseEvent(BaseEvent):
    """
    基于事件的 RPC 响应：数据管家返回查询结果
    """
    correlation_id: str
    data: List[Dict[str, Any]]
    success: bool = True
    error_msg: str = ""
    
# ==========================================
# 🌍 宏观状态与气候事件 (Macro Regime Events)
# ==========================================

@dataclass(kw_only=True)
class MacroRegimeChangeEvent(BaseEvent):
    """
    宏观市场状态切换事件 (全网广播)
    一旦状态机判定牛熊切换，将此事件抛入总线，实现全域解耦通知。
    """
    old_regime: str
    new_regime: str
    vix_level: float
    spy_trend: str
    rationale: str  # 状态切换的底层数学或大模型逻辑解释
    
# ==========================================
# 📡 路由与数据请求事件 (业务级事件)
# ==========================================

@dataclass
class ActiveOrdersSyncEvent(BaseEvent):
    active_orders: List[Dict[str, Any]] 

@dataclass
class NotificationEvent(BaseEvent):
    msg_type: str            
    title: str               
    content: str             
    image_path: str = ""   
    
# ==========================================
# 📰 情报与宏观事件
# ==========================================
@dataclass(kw_only=True)
class CorporateActionEvent(BaseEvent):
    """
    除权除息与拆合股事件
    用于触发底层特征引擎的自动前复权，防止 AI 产生暴跌幻觉。
    """
    symbol: str
    action_type: str  # "SPLIT" (拆合股) 或 "DIVIDEND" (派息)
    value: float      # Split ratio (如 4.0 代表 1拆4) 或 现金派息额 (如 0.50)
    ex_timestamp: float # 除权除息日的 Unix 时间戳

@dataclass
class NewsEvent(BaseEvent):
    """非结构化新闻与情绪事件"""
    symbol: str
    title: str
    content: str
    source: str  
    translated_title: Optional[str] = None
    translated_content: Optional[str] = None
    impact_level: str = "NORMAL"  
    published_ts: float = 0.0
    sentiment_score: float = 0.0  # 🌟 新增：NLP 情感极性分 (-1.0 极度利空 到 1.0 极度利好)

# ==========================================
# 🛠️ AI 原子工具箱与调度事件 (Agentic Tools & Scheduler)
# ==========================================

@dataclass(kw_only=True)
class AgentWakeUpEvent(BaseEvent):
    """
    探员唤醒事件：由调度引擎在特定时间点触发，唤醒处于“挂起”状态的探员。
    """
    agent_name: str         # 要唤醒的探员名称 (如 EarningsHacker)
    symbol: str             # 关注的标的
    task_id: str            # 挂起任务的唯一 ID
    context_data: Dict[str, Any] # 探员休眠前留下的上下文记忆 (如前一天的预期差数据)

@dataclass(kw_only=True)    
class TaskScheduleRequestEvent(BaseEvent):
    """
    任务定时挂起请求：探员向调度引擎申请一个未来的闹钟。
    """
    agent_name: str
    symbol: str
    delay_seconds: float
    context_data: Dict[str, Any]

@dataclass(kw_only=True)
class ToolExecutionRequestEvent(BaseEvent):
    """
    工具调用请求：探员向系统发出使用外部工具的请求。
    """
    tool_name: str
    arguments: Dict[str, Any]
    correlation_id: str     # 用于将结果回调给正确的探员

@dataclass
class OrderRequestEvent(BaseEvent):
    """
    🛒 意向订单请求事件 (Order Request Event)
    风控管线处理前、算法引擎接管时的数据载体。
    """
    # === 基础与决策属性 ===
    symbol: str
    action: ActionType     
    target_weight: float   
    confidence: float      
    current_price: float  
    
    # === 交易属性 ===
    source_signal_id: Optional[str] = None  # 父级 AI 决策的 Signal ID
    quantity: int = 0                       # 凯利引擎/仓位管理计算出的精确股数
    order_type: str = "MARKET"              # 订单类型 (MARKET, LIMIT 等)
    limit_price: Optional[float] = None     # 限价单的价格
    rationale: str = ""                     # 资金分配理由
    
    # === 🌟 算法交易与拆单专属属性 (Algo Execution) ===
    algo_name: str = "NONE"                 # 算法名称标识，如 "NONE", "TWAP", "VWAP"
    algo_duration: int = 0                  # 算法目标隐蔽时长(秒)，TWAP 专用
    parent_order_id: Optional[str] = None   # 冰山母单 ID，用于碎单的血缘溯源
    
    # === 🌟 扩展元数据字典 ===
    # 用于存放冰山进度 (slice_index, total_slices) 或其他非结构化透传数据
    metadata: Dict[str, Any] = field(default_factory=dict)
    
# ==========================================
# 🌟 新增：组合全域风险度量事件
# ==========================================
@dataclass(kw_only=True)
class PortfolioRiskEvent(BaseEvent):
    """
    组合风险状态事件
    由 RiskPipeline 定期广播，包含当前组合的 VaR 等风险度量，用于触发自动对冲保护伞。
    """
    total_assets: float
    buying_power: float
    portfolio_var: float
    var_ratio: float
    daily_pnl_pct: float
    
# ==========================================
# 🖥️ 新增：系统级硬件与网络遥测事件
# ==========================================
@dataclass(kw_only=True)
class SystemTelemetryEvent(BaseEvent):
    """
    系统遥测事件 (System Telemetry)
    由风控/监控组件广播，携带 CPU/RAM、API 延迟与总线积压情况，用于防范 OOM 与网络故障。
    """
    cpu_percent: float
    ram_percent: float
    # 🌟 升级：双维度延迟指标
    net_latency_ms: float   # 网络/柜台延迟 (Broker -> Local C++)
    proc_latency_ms: float  # 本地处理延迟 (Local C++ -> Asyncio Task)
    queue_size: int
    disk_usage: float = 0.0      # 🌟 新增：磁盘空间使用率
    active_tasks: int = 0        # 🌟 新增：活跃协程数
    uptime_sec: float = 0.0      # 🌟 新增：进程存活秒数
    
# ==========================================
# 🏦 财务审计与融券风控事件 (V6.5 新增)
# ==========================================

@dataclass(kw_only=True)
class EODSyncRequestEvent(BaseEvent):
    """
    盘末绝对对账与审计请求 (EOD Reconciliation)
    用于触发底层网关拉取券商真实资产快照，强行覆盖本地内存。
    """
    market: str             # 目标清算市场: "HK", "US", 或 "ALL"
    
@dataclass(kw_only=True)
class CashFlowSyncRequestEvent(BaseEvent):
    market: str
    clearing_date: str

@dataclass(kw_only=True)
class CashFlowSyncEvent(BaseEvent):
    account_id: str
    cashflows: List[Dict[str, Any]]

@dataclass(kw_only=True)
class TradingLimitQueryRequestEvent(BaseEvent):
    symbol: str
    price: float

@dataclass(kw_only=True)
class TradingLimitSyncEvent(BaseEvent):
    account_id: str
    limits: List[Dict[str, Any]]

@dataclass(kw_only=True)
class MarginRatioSyncRequestEvent(BaseEvent):
    symbols: List[str]

@dataclass(kw_only=True)
class MarginRatioSyncEvent(BaseEvent):
    rates: List[Dict[str, Any]]
    
# ==========================================
# 🤖 AI 算力与 Token 物理审计事件 (新增)
# ==========================================
@dataclass(kw_only=True)
class AITokenUsageEvent(BaseEvent):
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    
# 🌟 新增：由 SettlementEngine 算出的物理盈亏，请求总线异步落盘
@dataclass(kw_only=True)
class DecisionPnLUpdateEvent(BaseEvent):
    executed_order_id: str
    pnl_pct: float
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    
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