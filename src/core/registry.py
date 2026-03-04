"""
系统动态注册中心 (Plugin Registry)
负责读取配置、动态加载插件、管理依赖注入 (DI) 和生命周期 (Startup/Shutdown)。
"""
import importlib
import logging
from typing import Dict, List, Any
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.ports import IPlugin

logger = logging.getLogger(__name__)

class PluginRegistry:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        self.plugins: Dict[str, IPlugin] = {}

    def load_from_config(self, config: Dict[str, Any]):
        """根据配置装配插件"""
        active_plugins = config.get("active_plugins", {})
        
        for category, class_paths in active_plugins.items():
            for path in class_paths:
                try:
                    module_path, class_name = path.rsplit(".", 1)
                    module = importlib.import_module(module_path)
                    plugin_cls = getattr(module, class_name)
                    
                    # 依赖注入：实例化插件并传入内核引用
                    instance = plugin_cls(event_bus=self.event_bus, context=self.context)
                    self.plugins[path] = instance
                    logger.info(f"✅ 成功加载插件: [{category}] {class_name}")
                except Exception as e:
                    logger.error(f"❌ 插件加载失败 {path}: {e}", exc_info=True)

    async def start_all(self):
        """调用所有插件的启动钩子"""
        for plugin in self.plugins.values():
            if hasattr(plugin, "startup"):
                await plugin.startup()

    async def stop_all(self):
        """调用所有插件的关机钩子"""
        for plugin in self.plugins.values():
            if hasattr(plugin, "shutdown"):
                await plugin.shutdown()