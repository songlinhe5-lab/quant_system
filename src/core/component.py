from src.core.event_bus import EventBus
from src.core.context import SystemContext

class BaseComponent:
    """
    量化系统的基础生命细胞。
    极其纯粹：只负责核心依赖的注入，不包含任何强耦合的业务逻辑。
    """
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        # 呼叫派生类的专属初始化钩子
        self.on_init()

    def on_init(self) -> None:
        """生命周期钩子：留给子类去覆写，初始化自己的专属状态"""
        pass

    @property
    def plugin_config(self) -> dict:
        """
        便利魔法：子类可以通过 self.plugin_config 快捷获取同名配置。
        由于是按需懒加载，不会在初始化时强行绑定或报错。
        """
        return self.context.config.get("plugin_configs", {}).get(self.__class__.__name__, {})