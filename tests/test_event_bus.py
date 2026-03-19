import unittest
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from dataclasses import dataclass

# 假设 src.core.models 和 src.core.event_bus 路径已正确配置
from src.core.models import BaseEvent
from src.core.event_bus import EventBus

# ==========================================
# 🛠️ 测试专用事件模型 (Mock Events)
# ==========================================
@dataclass
class MockTradeEvent(BaseEvent):
    symbol: str
    price: float

@dataclass
class MockSystemEvent(BaseEvent):
    msg: str

class TestEventBus(unittest.IsolatedAsyncioTestCase):
    """
    🚀 系统核心事件总线 (EventBus) 单元测试
    针对发布-订阅、并发沙盒、跨线程安全及任务生命周期进行压测。
    """

    async def asyncSetUp(self):
        """测试准备：初始化干净的总线实例"""
        self.bus = EventBus()
        # 定义一个标准的异步处理器模拟
        self.mock_handler = AsyncMock()
        # 🌟 修复：注入 __qualname__ 以防止 EventBus 日志解析报错
        self.mock_handler.__qualname__ = "mock_handler"

    async def asyncTearDown(self):
        """测试清理：强制停止总线，防止协程泄露"""
        await self.bus.stop()

    # ==========================================
    # 1. 基础功能测试 (Pub/Sub)
    # ==========================================
    async def test_subscribe_and_publish_success(self):
        """测试场景：正常订阅并发布事件，验证处理器被准确调用"""
        event = MockTradeEvent(symbol="AAPL", price=150.0)
        
        # 1. 订阅
        self.bus.subscribe(MockTradeEvent, self.mock_handler)
        
        # 2. 发布 (非阻塞)
        self.bus.publish(event)
        
        # 3. 等待总线处理完成
        await self.bus.wait_until_complete()
        
        # 4. 断言验证
        self.mock_handler.assert_called_once_with(event)

    async def test_unsubscribe_logic(self):
        """测试场景：取消订阅后，后续发布的事件不应再触发该处理器"""
        event = MockTradeEvent(symbol="TSLA", price=170.0)
        
        self.bus.subscribe(MockTradeEvent, self.mock_handler)
        self.bus.unsubscribe(MockTradeEvent, self.mock_handler)
        
        self.bus.publish(event)
        await self.bus.wait_until_complete()
        
        # 处理器不应被调用
        self.mock_handler.assert_not_called()

    async def test_multiple_subscribers(self):
        """测试场景：同一事件挂载多个处理器，验证并发分发"""
        handler_a = AsyncMock()
        handler_a.__qualname__ = "handler_a"
        handler_b = AsyncMock()
        handler_b.__qualname__ = "handler_b"
        event = MockSystemEvent(msg="System Boot")
        
        self.bus.subscribe(MockSystemEvent, handler_a)
        self.bus.subscribe(MockSystemEvent, handler_b)
        
        self.bus.publish(event)
        await self.bus.wait_until_complete()
        
        handler_a.assert_called_once()
        handler_b.assert_called_once()

    # ==========================================
    # 2. 核心鲁棒性测试 (Sandbox & Tasks)
    # ==========================================
    async def test_sandbox_isolation_failure(self):
        """测试场景：验证沙盒隔离——当其中一个插件处理崩溃时，不应影响其他插件"""
        # 1. 构造一个会抛出异常的“有毒”插件
        evil_handler = AsyncMock(side_effect=Exception("Plugin Crash!"))
        evil_handler.__qualname__ = "evil_handler"
        # 2. 构造一个正常的“健康”插件
        healthy_handler = AsyncMock()
        healthy_handler.__qualname__ = "healthy_handler"
        
        event = MockTradeEvent(symbol="BTC", price=60000.0)
        
        self.bus.subscribe(MockTradeEvent, evil_handler)
        self.bus.subscribe(MockTradeEvent, healthy_handler)
        
        # 3. 发布事件。即使 evil_handler 报错，也不会阻塞整个 loop
        self.bus.publish(event)
        await self.bus.wait_until_complete()
        
        # 4. 断言验证：健康插件必须依然成功执行
        evil_handler.assert_called_once()
        healthy_handler.assert_called_once()

    async def test_active_tasks_cleanup(self):
        """测试场景：验证强引用池的管理，任务完成后必须自动移除防止内存泄露"""
        self.bus.subscribe(MockTradeEvent, self.mock_handler)
        
        # 发布 10 个事件
        for i in range(10):
            self.bus.publish(MockTradeEvent(symbol="STK", price=float(i)))
            
        # 瞬间检查引用池，应该有任务在跑
        self.assertGreater(len(self.bus._active_tasks), 0)
        
        # 等待结束
        await self.bus.wait_until_complete()
        
        # 🌟 核心断言：引用池必须归零
        self.assertEqual(len(self.bus._active_tasks), 0)

    # ==========================================
    # 3. 跨线程安全测试
    # ==========================================
    async def test_publish_threadsafe_routing(self):
        """测试场景：验证 publish_threadsafe 是否正确路由至 loop.call_soon_threadsafe"""
        event = MockTradeEvent(symbol="NVDA", price=900.0)
        
        # 模拟 asyncio 循环的 threadsafe 接口
        with patch.object(self.bus.loop, 'call_soon_threadsafe') as mock_threadsafe:
            self.bus.publish_threadsafe(event)
            
            # 验证方法被调用，且第一个参数是 publish 自身
            mock_threadsafe.assert_called_once()
            args = mock_threadsafe.call_args[0]
            self.assertEqual(args[0], self.bus.publish)
            self.assertEqual(args[1], event)

    # ==========================================
    # 4. 生命周期管理测试
    # ==========================================
    async def test_bus_stop_cancellation(self):
        """测试场景：当总线停止时，所有正在飞行的任务都应被取消"""
        # 构造一个极慢的处理器，模拟长时间运行的任务
        async def slow_handler(ev):
            await asyncio.sleep(10)
            
        self.bus.subscribe(MockTradeEvent, slow_handler)
        self.bus.publish(MockTradeEvent("SLOW", 1.0))
        
        # 验证池子里有活跃任务
        self.assertEqual(len(self.bus._active_tasks), 1)
        
        # 1. 突然停止总线
        await self.bus.stop()
        
        # 2. 验证任务池已被物理清空
        self.assertEqual(len(self.bus._active_tasks), 0)

if __name__ == '__main__':
    unittest.main()