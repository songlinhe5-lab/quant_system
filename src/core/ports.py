"""
系统核心接口契约 (Core Ports / Interfaces)
使用 Protocol 定义鸭子类型。所有插件必须遵守这些契约，内核仅通过这些契约与外部交互。
"""
from typing import Protocol, List, Dict, Any, Optional
from src.core.models import StockEntity, SignalEvent, OrderEvent

class IPlugin(Protocol):
    """
    所有插件的基础契约
    规定了微内核架构下的生命周期钩子
    """
    async def startup(self) -> None: ...
    async def shutdown(self) -> None: ...

class IProvider(IPlugin, Protocol):
    """
    数据源插件契约 (感知边界)
    负责从外部世界拉取行情或静态投研数据
    """
    async def fetch_universe(self, filters: Dict[str, Any]) -> List[str]: ...
    async def fetch_details(self, symbols: List[str]) -> List[StockEntity]: ...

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