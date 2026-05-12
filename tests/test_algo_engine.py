import unittest
from unittest.mock import MagicMock, AsyncMock, patch
import asyncio
import time

from src.plugins.domain_events import OrderRequestEvent
from src.plugins.execution.algo_execution_engine import AlgoExecutionEngine

# 🌟 核心修复：提前保存真实的 asyncio.sleep 引用，防止被 Mock 全局污染
real_asyncio_sleep = asyncio.sleep

class TestAlgoExecutionEngine(unittest.IsolatedAsyncioTestCase):
    """
    🧊 智能算法交易引擎 (AlgoExecutionEngine) 核心单元测试
    针对最新版本的属性对齐与异常防护逻辑进行压测
    """
    async def asyncSetUp(self):
        # 1. 伪造事件总线与系统上下文
        self.event_bus = MagicMock()
        self.context = MagicMock()
        self.context.now_ts = time.time()
        
        # 模拟美股(1股/手)与港股(100股/手)的手数限制
        self.context.lot_sizes = {"US.AAPL": 1, "HK.00700": 100}
        
        # 2. 挂载引擎
        self.engine = AlgoExecutionEngine(event_bus=self.event_bus, context=self.context)
        
        await self.engine.startup()

    async def asyncTearDown(self):
        await self.engine.shutdown()

    def _create_mock_order_event(self, **kwargs) -> MagicMock:
        """辅助方法：构造完美的 Mock 订单事件"""
        event = MagicMock(spec=OrderRequestEvent)
        event.symbol = kwargs.get("symbol", "US.AAPL")
        event.action = kwargs.get("action", "BUY")
        event.quantity = kwargs.get("quantity", 1000)
        event.order_type = kwargs.get("order_type", "MARKET")
        
        # 新版必填字段与继承字段
        event.target_weight = kwargs.get("target_weight", 0.5)
        event.confidence = kwargs.get("confidence", 85.0)
        event.current_price = kwargs.get("current_price", 150.0)
        event.source_signal_id = kwargs.get("source_signal_id", "SIG_123")
        event.rationale = kwargs.get("rationale", "Test Rationale")
        event.limit_price = kwargs.get("limit_price", None)
        
        # 算法专项字段
        event.algo_name = kwargs.get("algo_name", "TWAP")
        event.algo_duration = kwargs.get("algo_duration", 1800)
        event.parent_order_id = kwargs.get("parent_order_id", None)
        event.event_id = kwargs.get("event_id", f"E_{int(time.time())}")
        
        # 元数据字典，必须是真实的 dict 以便引擎执行 .copy()
        event.metadata = kwargs.get("metadata", {"strategy_name": "EventDrivenAlpha"})
        return event

    async def test_ignore_none_algo(self):
        """测试场景：引擎应当无视没有 algo_name (或者 NONE) 的普通订单"""
        event = self._create_mock_order_event(algo_name="NONE")
        
        await self.engine.on_order_request(event)
        
        # 验证没有创建任何后台拆单任务
        self.assertEqual(len(self.engine.active_algos), 0)

    async def test_invalid_qty_zero(self):
        """测试场景：防范非法数量输入导致死循环或除零错误"""
        # 模拟一个数量为 0 的异常订单
        event = self._create_mock_order_event(algo_name="TWAP", quantity=0)
        
        await self.engine.on_order_request(event)
        await real_asyncio_sleep(0.05) # 让异步任务运转一下
        
        # 验证总线没有发布任何子单，且任务立刻退出
        self.event_bus.publish.assert_not_called()
        self.assertEqual(len(self.engine.active_algos), 0)

    async def test_degradation_small_qty(self):
        """测试场景：当数量过小时（小于3手），应该降级为直接市价发单，不拆分"""
        # 设定：港股腾讯，每次最少买100股。现在只买200股，不足以拆成3份。
        event = self._create_mock_order_event(
            algo_name="TWAP", 
            symbol="HK.00700", 
            quantity=200,
            metadata={"source": "test_degrade"}
        )
        
        # 为了捕获内部创建的 OrderRequestEvent 实例，我们 Patch 掉它
        with patch('src.plugins.execution.algo_engine.OrderRequestEvent') as MockEvent:
            await self.engine.on_order_request(event)
            await real_asyncio_sleep(0.05)
            
            # 验证退化降级：子单被直接发出
            self.event_bus.publish.assert_called_once()
            
            # 验证创建子单时的参数是否正确继承了母单
            MockEvent.assert_called_once()
            call_kwargs = MockEvent.call_args[1]
            self.assertEqual(call_kwargs["quantity"], 200)
            self.assertEqual(call_kwargs["target_weight"], event.target_weight)
            self.assertEqual(call_kwargs["confidence"], event.confidence)
            self.assertTrue("TWAP Iceberg Slice 1/1" in call_kwargs["rationale"])

    # 🌟 核心修复：精准缩小 Patch 的作用域，只拦截引擎内部的休眠，放过测试协程的休眠
    @patch('src.plugins.execution.algo_engine.asyncio.sleep', new_callable=AsyncMock)
    async def test_twap_slicing_logic(self, mock_sleep):
        """测试场景：正常大单 TWAP 拆分，验证切片数、抗 HFT 微扰机制及元数据继承"""
        event = self._create_mock_order_event(
            algo_name="TWAP",
            symbol="US.AAPL",
            quantity=1000,
            algo_duration=1800,  # 30分钟，应切 10 刀
            metadata={"original_tag": "keep_me"}
        )
        
        await self.engine.on_order_request(event)
        
        # 🌟 这里的 asyncio.sleep 依然是真实的，它会主动让出 CPU 供后台任务狂奔
        for _ in range(50):
            if not self.engine.active_algos:
                break
            await real_asyncio_sleep(0.01)
            
        # 根据算法: 1800s // 180s = 10 刀。每刀应为 1000/10 = 100 股。
        self.assertEqual(self.event_bus.publish.call_count, 10)
        
        # 🌟 修复核心：彻底抛弃脆弱的 MockEvent 劫持，直接提取并检验最后一个实际被发布的真实 Dataclass 对象
        last_published_obj = self.event_bus.publish.call_args_list[-1][0][0]
        
        self.assertEqual(last_published_obj.quantity, 100)
        self.assertEqual(last_published_obj.current_price, event.current_price)
        self.assertIn("TWAP Iceberg Slice 10/10", last_published_obj.rationale)
        
        self.assertEqual(last_published_obj.algo_name, "NONE")
        self.assertEqual(last_published_obj.parent_order_id, str(event.event_id))
        
        # 🌟 核心验证：元数据深拷贝与合并是否成功
        merged_meta = last_published_obj.metadata
        self.assertEqual(merged_meta["original_tag"], "keep_me")
        self.assertEqual(merged_meta["slice_index"], 10)
        self.assertTrue(merged_meta["is_algo_child"])
        
        # 检查抗 HFT 休眠抖动机制是否被触发 (总共10刀，最后1刀后不需要等待，所以是 9 次)
        self.assertEqual(mock_sleep.call_count, 9)

    async def test_shutdown_cancellation(self):
        """测试场景：模拟系统意外关机，验证任务生命周期管控 (内存泄露防护)"""
        # 🌟 核心修复：移除有缺陷的 mock_sleep 拦截，直接利用真实的异步事件循环
        # 发送一个隐藏期长达 3600 秒的任务，它发完第一刀后会自然进入真实的长休眠状态
        event = self._create_mock_order_event(algo_name="TWAP", quantity=5000, algo_duration=3600)
        
        await self.engine.on_order_request(event)
        
        # 让出执行权极短的时间，允许后台任务完成首次发单并进入 asyncio.sleep() 阻塞
        await real_asyncio_sleep(0.05)
        
        # 验证任务正在内存中稳稳挂起
        self.assertEqual(len(self.engine.active_algos), 1)
        
        # 触发系统的平滑关机指令
        await self.engine.shutdown()
        
        # 再次让出执行权，使得协程内部收到 CancelledError 异常，并执行 finally 块中的清理逻辑
        await real_asyncio_sleep(0.05)
        
        # 验证任务的取消动作已被妥善处理，且活跃列表已被完美清空
        self.assertEqual(len(self.engine.active_algos), 0)

if __name__ == '__main__':
    unittest.main()