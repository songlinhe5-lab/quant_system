"""
业务领域与扩展事件契约 (Domain & Plugin Events)
包含特定插件交互、路由请求、RPC通信、数据回放等业务级事件。
"""
from dataclasses import dataclass
from typing import List, Dict, Any, Optional
from functools import cached_property
import pandas as pd

# 引入核心层的基类与枚举
from src.core.models import BaseEvent, ActionType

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
    
@dataclass
class OrderRequestEvent(BaseEvent):
    """风控管线处理前的意向订单请求"""
    symbol: str
    action: ActionType     
    target_weight: float   
    confidence: float      
    current_price: float  
    source_signal_id: Optional[str] = None  # 父级 AI 决策的 Signal ID
    quantity: int = 0                       # 凯利引擎计算出的精确股数
    order_type: str = "MARKET"              # 订单类型
    rationale: str = ""                     # 资金分配理由 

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