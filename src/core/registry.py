"""
系统动态注册中心 (Plugin Registry)
负责读取配置、动态加载插件、管理依赖注入 (DI) 和生命周期 (Startup/Shutdown)。
"""
import importlib
import logging
from typing import Dict, List, Any
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.ports import IPlugin  # 🌟 引入协议
from src.plugins.domain_ports import IStreamingProvider, IHistoricalProvider, INewsProvider
from src.plugins.gateway.market_data_gateway import MarketDataGateway

logger = logging.getLogger(__name__)

class PluginRegistry:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        self.plugins: Dict[str, IPlugin] = {}

    def load_from_config(self, config: Dict[str, Any]):
        """根据配置装配插件"""
        active_plugins = config.get("active_plugins", {})
        
        # 🚨 探针 1：看看系统到底有没有从 YAML 里读到 'providers' 这个 key！
        print(f"\n🕵️‍♂️ [DEBUG] 实际读取到的 active_plugins 类别: {list(active_plugins.keys())}")
        
        for category, class_paths in active_plugins.items():
            # 🚨 探针 2：看看它准备加载什么路径
            print(f"🕵️‍♂️ [DEBUG] 准备加载类别: {category} -> {class_paths}")
            for path in class_paths:
                try:
                    module_path, class_name = path.rsplit(".", 1)
                    module = importlib.import_module(module_path)
                    plugin_cls = getattr(module, class_name)
                    
                    # 1. 依赖注入：实例化插件并传入内核引用
                    instance = plugin_cls(event_bus=self.event_bus, context=self.context)
                    
                    # ---------------------------------------------------------
                    # 🚨 2. 核心底盘挂载：如果是时钟引擎，优先装配到系统上下文的插槽中
                    if category == "time_clocks":
                        self.context.clock = instance
                        logger.info(f"⚙️ [内核装配] 成功将时钟引擎 [{class_name}] 接入系统总线。")
                    # ---------------------------------------------------------
                                        # 3. 统一注册到生命周期管理器
                    self.plugins[path] = instance
                    self.context.plugins = self.plugins
                    logger.info(f"✅ 成功加载插件: [{category}] {class_name}")
                    
                except Exception as e:
                    # 🚨 探针 3：把被默默吞掉的报错强行打印出来！
                    print(f"\n💥 [致命拦截] 加载 {path} 失败！原因: {repr(e)}\n")
                    logger.error(f"❌ 插件加载失败 {path}: {e}", exc_info=True)

    async def start_all(self):
        """调用所有插件的启动钩子"""
        # 安全检查：确保系统点火前，心脏（时钟）已经装好了
        if getattr(self.context, 'clock', None) is None:
            logger.critical("🚨 致命错误：系统上下文中未找到有效的时钟组件 (IClock)，点火中止！")
            raise RuntimeError("Missing IClock component in SystemContext")
            
        for plugin in self.plugins.values():
            if hasattr(plugin, "startup"):
                await plugin.startup()

    async def stop_all(self):
        """调用所有插件的关机钩子"""
        for plugin in self.plugins.values():
            if hasattr(plugin, "shutdown"):
                await plugin.shutdown()