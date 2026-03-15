import datetime

import pytest
import asyncio
from src.core.context import SystemContext
from src.core.event_bus import EventBus
from src.core.models import OrderEvent, ActionType
from src.plugins.execution.algo_engine import AlgoExecutionEngine

class MockEventBus(EventBus):
    """伪造总线，用于收集切片发出的子单"""
    def __init__(self):
        self.published_events = []
    def subscribe(self, *args, **kwargs): pass
    def publish(self, event):
        self.published_events.append(event)

class MockContext(SystemContext):
    def __init__(self):
        # ts = 1700000000.0
        # dt = datetime.datetime.fromtimestamp(ts)
        # self.clock = datetime.datetime.fromtimestamp(1700000000.0)
        # self.now_ts = 1700000000.0
        self.lot_sizes = {"HK.00700": 100, "US.AAPL": 1}

@pytest.fixture
async def algo_engine(event_bus, system_context):
    engine = AlgoExecutionEngine(event_bus=MockEventBus(), context=system_context)
    await engine.startup()
    return engine

@pytest.mark.asyncio
async def test_twap_slicing_math(algo_engine):
    """
    ⚔️ 冰山算法压测：整手切片数学逻辑验证
    场景：母单要买 1000 股 HK.00700 (一手100股)，要求 30 分钟 (1800秒) 内发完。
    期望：应该被切成若干刀，每刀必须是 100 的整数倍，且总和等于 1000。
    """
    parent_order = OrderEvent(
        event_id="PARENT_TWAP_001",
        signal_id="SIG_001",
        symbol="HK.00700",
        action=ActionType.BUY,
        quantity=1000,
        price=300.0,
        algo_name="TWAP",
        algo_duration=1800 # 30分钟
    )
    
    # 模拟系统：为了测试不真正休眠，我们临时替换掉 asyncio.sleep
    # 这样测试可以瞬间跑完
    original_sleep = asyncio.sleep
    async def mock_sleep(delay): pass
    asyncio.sleep = mock_sleep

    try:
        # 触发算法引擎
        await algo_engine.on_order_event(parent_order)
        
        # 等待切片协程执行完毕
        for task in list(algo_engine.active_algos.values()):
            await task
            
    finally:
        asyncio.sleep = original_sleep # 恢复

    # 提取总线上拦截到的所有子单
    child_orders = [evt for evt in algo_engine.event_bus.published_events if isinstance(evt, OrderEvent)]
    
    # 断言 1：必须有子单被发射
    assert len(child_orders) > 1
    
    total_sliced_qty = 0
    for i, child in enumerate(child_orders):
        # 断言 2：子单的 algo_name 必须是 NONE，以欺骗底层发单网关
        assert child.algo_name == "NONE"
        # 断言 3：子单的 parent_order_id 必须印上母单的 ID
        assert child.parent_order_id == "PARENT_TWAP_001"
        # 断言 4：每刀的数量必须是 lot_size (100) 的倍数，绝不能产生碎股
        assert child.quantity % 100 == 0
        total_sliced_qty += child.quantity
        
    # 断言 5：化整为零后的最终总和，必须一分不差地等于母单总量！
    assert total_sliced_qty == 1000