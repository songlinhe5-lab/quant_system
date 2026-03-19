import unittest
from unittest.mock import MagicMock, AsyncMock, patch
import asyncio
from typing import Dict, Any

# 假设路径如下，请根据实际项目结构微调
from src.core.registry import PluginRegistry
from src.core.event_bus import EventBus
from src.core.context import SystemContext

class TestPluginRegistry(unittest.IsolatedAsyncioTestCase):
    """
    系统动态注册中心 (PluginRegistry) 单元测试
    覆盖：配置加载、动态模块导入、核心时钟挂载及生命周期链式调用。
    """

    async def asyncSetUp(self):
        """测试准备：初始化内核总线与上下文环境"""
        self.mock_bus = MagicMock(spec=EventBus)
        self.mock_context = MagicMock(spec=SystemContext)
        # 初始化时 context.clock 应为空
        self.mock_context.clock = None
        self.registry = PluginRegistry(self.mock_bus, self.mock_context)

    # ==========================================
    # 1. 插件加载逻辑测试 (load_from_config)
    # ==========================================

    @patch("importlib.import_module")
    def test_load_from_config_success(self, mock_import):
        """测试场景：正常加载标准插件，验证依赖注入与注册成功"""
        # 1. 模拟插件类
        mock_plugin_cls = MagicMock()
        mock_instance = mock_plugin_cls.return_value
        
        # 2. 模拟模块导入过程
        mock_module = MagicMock()
        setattr(mock_module, "MyStrategy", mock_plugin_cls)
        mock_import.return_value = mock_module

        config = {
            "active_plugins": {
                "strategies": ["plugins.strategies.my_strategy.MyStrategy"]
            }
        }

        # 3. 执行加载
        self.registry.load_from_config(config)

        # 验证类被实例化，且传入了正确的 event_bus 和 context (依赖注入)
        mock_plugin_cls.assert_called_once_with(event_bus=self.mock_bus, context=self.mock_context)
        
        # 验证插件被记录到注册表及上下文中
        path = "plugins.strategies.my_strategy.MyStrategy"
        self.assertIn(path, self.registry.plugins)
        self.assertEqual(self.registry.plugins[path], mock_instance)
        self.assertEqual(self.mock_context.plugins, self.registry.plugins)

    @patch("importlib.import_module")
    def test_load_time_clock_special_mounting(self, mock_import):
        """测试场景：加载时钟引擎，验证其是否被特殊挂载到内核插槽"""
        mock_clock_cls = MagicMock()
        mock_clock_instance = mock_clock_cls.return_value
        
        mock_module = MagicMock()
        setattr(mock_module, "SystemClock", mock_clock_cls)
        mock_import.return_value = mock_module

        config = {
            "active_plugins": {
                "time_clocks": ["plugins.clocks.system_clock.SystemClock"]
            }
        }

        self.registry.load_from_config(config)

        # 🌟 核心断言：时钟引擎必须被直接挂载到 context.clock
        self.assertEqual(self.mock_context.clock, mock_clock_instance)

    @patch("importlib.import_module")
    def test_load_plugin_failure_handling(self, mock_import):
        """测试场景：模拟模块不存在或类名错误，验证容错逻辑"""
        # 模拟导入异常
        mock_import.side_effect = ImportError("Module not found")

        config = {
            "active_plugins": {
                "providers": ["non_existent_module.BadProvider"]
            }
        }

        # 执行时不应崩溃抛出异常，而是记录错误并跳过
        try:
            self.registry.load_from_config(config)
        except Exception as e:
            self.fail(f"load_from_config raised {type(e).__name__} unexpectedly!")

        # 验证插件列表仍为空
        self.assertEqual(len(self.registry.plugins), 0)

    # ==========================================
    # 2. 启动逻辑测试 (start_all)
    # ==========================================

    async def test_start_all_success(self):
        """测试场景：正常启动，验证所有插件的 startup 被调用"""
        # 准备两个 Mock 插件
        p1 = MagicMock()
        p1.startup = AsyncMock()
        p2 = MagicMock()
        p2.startup = AsyncMock()
        
        self.registry.plugins = {"path1": p1, "path2": p2}
        # 模拟已安装时钟
        self.mock_context.clock = MagicMock()

        await self.registry.start_all()

        p1.startup.assert_called_once()
        p2.startup.assert_called_once()

    async def test_start_all_missing_clock_error(self):
        """测试场景：缺失时钟引擎时启动，验证致命错误抛出"""
        self.mock_context.clock = None
        
        with self.assertRaises(RuntimeError) as cm:
            await self.registry.start_all()
        
        self.assertIn("Missing IClock", str(cm.exception))

    # ==========================================
    # 3. 停止逻辑测试 (stop_all)
    # ==========================================

    async def test_stop_all(self):
        """测试场景：全系统停机，验证所有插件的 shutdown 被调用"""
        p1 = MagicMock()
        p1.shutdown = AsyncMock()
        
        self.registry.plugins = {"path1": p1}

        await self.registry.stop_all()

        p1.shutdown.assert_called_once()

if __name__ == "__main__":
    unittest.main()