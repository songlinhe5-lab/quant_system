"""
业务领域接口契约 (Domain Ports / Interfaces)
定义了交易、行情、资管、AI 等业务相关的具体接口规范。
基于核心层的 IPlugin 进行业务扩展。
"""
from typing import Optional, Protocol, List, Dict, Any, runtime_checkable

# 引入核心层的基底契约
from src.core.ports import IPlugin

# ==========================================
# 🗄️ 数据提供商族 (Data Providers)
# ==========================================
@runtime_checkable
class IHistoricalProvider(IPlugin, Protocol):
    """历史数据拉取契约 (Pull-based, 如 YFinance, 本地数据库)"""
    
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]: 
        """同步/异步拉取历史 K 线片段"""
        ...
        
    async def fetch_fundamentals(self, symbol: str) -> Dict[str, Any]: 
        """获取公司基本面或财报快照"""
        ...

@runtime_checkable
class IStreamingProvider(IPlugin, Protocol):
    """实时流式数据订阅契约 (Push-based, 如 FutuOpenD, WebSocket)"""
    
    async def subscribe(self, symbols: List[str]) -> None: 
        """向底层发起真实订阅，成功后将源源不断产生 TickEvent 推入总线"""
        ...
        
    async def unsubscribe(self, symbols: List[str]) -> None: 
        """取消底层订阅，释放连接资源"""
        ...

@runtime_checkable
class INewsProvider(IPlugin, Protocol):
    """实时新闻与另类数据订阅契约"""
    
    async def subscribe_news(self, symbols: List[str]) -> None:
        """监听标的关联的突发新闻，产生 NewsEvent 推入总线"""
        ...

# ==========================================
# 🧠 业务逻辑域标记接口 (Marker Interfaces)
# ==========================================
class IMarketDataGateway(IPlugin, Protocol):
    """统一数据路由网关契约"""
    def register_provider(self, provider_type: str, provider_instance: IPlugin) -> None: ...

class IStrategy(IPlugin, Protocol):
    """策略组件契约 (仅作为标记接口)"""
    pass

class IRisk(IPlugin, Protocol):
    """风控组件契约 (仅作为标记接口)"""
    pass

class IBroker(IPlugin, Protocol):
    """交易执行网关契约 (仅作为标记接口)"""
    pass

# ==========================================
# 🛠️ AI 拓展能力契约 (Agent Tooling)
# ==========================================
@runtime_checkable
class ISkill(IPlugin, Protocol):
    """
    AI 技能插件契约 (Function Calling 工具箱)
    为 Agent 提供与外部世界交互的原子化能力
    """
    @property
    def name(self) -> str: ...
    
    @property
    def description(self) -> str: ...
    
    async def execute(self, **kwargs) -> Any: 
        """执行具体技能，返回非结构化或结构化结果"""
        ...

# ==========================================
# 💼 资管与状态网关 (State Gateway)
# ==========================================
@runtime_checkable
class IPortfolioService(Protocol):
    """
    资产组合读取服务接口 (The Read-Only State Gateway)
    遵循依赖倒置原则，消除 AI 和 风控 对具体内存资管类的强耦合。
    """
    @property
    def global_positions(self) -> Dict[str, float]:
        """获取全域标的持仓聚合字典"""
        ...
        
    @property
    def global_total_assets(self) -> float:
        """获取全域总资产"""
        ...

    @property
    def global_buying_power(self) -> float:
        """获取全域可用购买力"""
        ...

    def get_global_symbol_qty(self, symbol: str) -> float:
        """快速查询单一标的的全域持有量"""
        ...
        
# ==========================================
# 🌍 宏观状态机评估器契约 (Macro Regime)
# ==========================================
@runtime_checkable
class IRegimeEvaluator(Protocol):
    """
    宏观状态评估器契约 (Macro Regime Evaluator)
    实现该接口以提供不同的宏观状态判定逻辑 (如 VIX 阈值、SPY 趋势、LLM 综合判定)。
    符合开闭原则，支持无限横向热插拔扩展。
    """
    @property
    def name(self) -> str: ...
    
    async def evaluate(self, current_regime: str, latest_features: Dict[str, Dict[str, Any]], now_ts: float) -> Optional[str]:
        """
        评估当前宏观状态。
        返回 None 表示继续维持当前状态，否则返回目标状态枚举字符串 (如 'BEAR_CRASH', 'BULL_TREND')
        """
        ...