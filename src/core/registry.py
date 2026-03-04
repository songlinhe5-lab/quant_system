"""
系统动态注册中心 (Plugin Registry)
负责读取配置、动态加载插件、管理依赖注入 (DI) 和生命周期 (Startup/Shutdown)。
"""
import importlib
import logging
from typing import Dict, Any, List

logger = logging.getLogger(__name__)

class PluginRegistry:
    def __init__(self, event_bus):
        self.event_bus = event_bus
        self._plugins: Dict[str, Any] = {}

    def load_from_config(self, config: Dict[str, Any]) -> None:
        """
        根据 config.yaml 动态加载插件
        """
        logger.info("⚙️ 开始组装系统插件...")
        
        # 遍历配置中的激活插件列表
        active_plugins = config.get("active_plugins", {})
        for category, plugin_paths in active_plugins.items():
            if isinstance(plugin_paths, str):
                plugin_paths = [plugin_paths]
                
            for path in plugin_paths:
                self._instantiate_plugin(category, path)

    def _instantiate_plugin(self, category: str, full_path: str) -> None:
        """
        利用 Python 反射机制动态实例化插件类
        """
        try:
            module_path, class_name = full_path.rsplit(".", 1)
            module = importlib.import_module(module_path)
            plugin_class = getattr(module, class_name)
            
            # 实例化插件，按需注入 EventBus
            # 这里可以根据插件的具体契约 (Port) 决定传入什么参数
            plugin_instance = plugin_class(event_bus=self.event_bus)
            
            self._plugins[class_name] = plugin_instance
            logger.info(f"✅ [挂载成功] {category}: {class_name}")
            
        except Exception as e:
            logger.error(f"❌ [挂载失败] 无法加载插件 {full_path}: {e}", exc_info=True)
            raise

    async def startup_all(self) -> None:
        """触发所有长连接/数据库插件的启动钩子"""
        for name, plugin in self._plugins.items():
            if hasattr(plugin, 'startup'):
                logger.info(f"🚀 启动插件后台服务: {name}")
                await plugin.startup()

    async def shutdown_all(self) -> None:
        """优雅销毁，释放资源"""
        for name, plugin in self._plugins.items():
            if hasattr(plugin, 'shutdown'):
                logger.info(f"🛑 销毁插件释放资源: {name}")
                await plugin.shutdown()