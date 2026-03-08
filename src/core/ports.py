"""
系统核心接口契约 (Core Ports / Interfaces)
使用 Protocol 定义鸭子类型。所有插件必须遵守这些契约，内核仅通过这些契约与外部交互。
"""
from datetime import datetime
from typing import Protocol, List, Dict, Any, Optional, runtime_checkable
from src.core.models import StockEntity, SignalEvent, OrderEvent

class IPlugin(Protocol):
    """
    所有插件的基础契约
    规定了微内核架构下的生命周期钩子
    """
    async def startup(self) -> None: ...
    async def shutdown(self) -> None: ...

# class IProvider(IPlugin, Protocol):
#     """
#     数据源插件契约 (感知边界)
#     负责从外部世界拉取行情或静态投研数据
#     """
#     async def fetch_universe(self, filters: Dict[str, Any]) -> List[str]: ...
#     async def fetch_details(self, symbols: List[str]) -> List[StockEntity]: ...
# ==========================================
# 🗄️ 历史数据获取族 (Pull-based)
# ==========================================
@runtime_checkable
class IHistoricalProvider(IPlugin, Protocol):
    """历史数据拉取契约 (如 YFinance, 数据库读取)"""
    
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]: 
        """同步/异步拉取历史 K 线片段"""
        ...
        
    async def fetch_fundamentals(self, symbol: str) -> Dict[str, Any]: 
        """获取公司基本面或财报快照"""
        ...

# ==========================================
# ⚡ 实时流式数据族 (Push-based)
# ==========================================
@runtime_checkable
class IStreamingProvider(IPlugin, Protocol):
    """实时流式数据订阅契约 (如 FutuOpenD, WebSocket)"""
    
    async def subscribe(self, symbols: List[str]) -> bool: 
        """向底层交易所发起真实订阅，成功后将源源不断产生 TickEvent 推入总线"""
        ...
        
    async def unsubscribe(self, symbols: List[str]) -> bool: 
        """取消底层订阅，释放连接资源"""
        ...

@runtime_checkable
class INewsProvider(IPlugin, Protocol):
    """实时新闻与另类数据订阅契约"""
    
    async def subscribe_news(self, symbols: List[str]) -> bool:
        """监听标的关联的突发新闻，产生 NewsEvent"""
        ...

# ==========================================
# 🌐 终极路由网关 (Gateway)
# ==========================================
class IMarketDataGateway(IPlugin, Protocol):
    """统一数据路由网关契约 (策略只需对接到这里)"""
    
    def register_provider(self, provider_type: str, provider_instance: IPlugin) -> None:
        """注册底层的具体 Provider (如 Futu, Binance)"""
        ...

class IStrategy(IPlugin, Protocol):
    """
    策略组件契约 (决策大脑)
    负责接收 Tick 数据，执行逻辑计算并产出 Signal。
    核心驱动逻辑通过事件总线订阅实现，此处仅继承基础生命周期。
    """
    pass

class ISkill(IPlugin, Protocol):
    """
    AI 技能插件契约 (工具箱)
    为 Agent 提供原子化的函数调用 (Function Calling) 能力
    """
    @property
    def name(self) -> str: ...
    
    @property
    def description(self) -> str: ...
    
    async def execute(self, **kwargs) -> Optional[SignalEvent]: ...

class IRisk(IPlugin, Protocol):
    """
    风控插件契约 (安全防火墙)
    负责在 Signal 转化为 Order 前进行规则拦截与资金校验
    """
    async def check(self, signal: SignalEvent) -> bool: ...

class IBroker(IPlugin, Protocol):
    """
    交易执行契约 (物理网关)
    负责将最终的 Order 路由到真实的券商或本地模拟撮合引擎
    """
    async def submit_order(self, order: OrderEvent) -> bool: ...
    async def cancel_order(self, order_id: str) -> bool: ...
    
class IClock(Protocol):
    @property
    def now(self) -> datetime:
        """获取当前系统/回测时间"""
        ...
        
    async def sleep(self, seconds: float):
        """
        休眠等待。
        - 实时模式下：真正阻塞等待 N 秒。
        - 回测模式下：瞬间跳过，仅出让协程控制权。
        """
        ...