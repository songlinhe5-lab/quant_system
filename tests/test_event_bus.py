import pytest
import asyncio
from datetime import datetime
from src.core.event_bus import EventBus
from src.core.models import BaseEvent

@pytest.mark.asyncio
async def test_event_bus_flow():
    bus = EventBus()
    received_events = []

    # 模拟一个简单的订阅者
    async def mock_handler(event: BaseEvent):
        received_events.append(event)

    # 1. 订阅测试事件
    bus.subscribe(BaseEvent, mock_handler)

    # 2. 发布事件
    test_event = BaseEvent(event_id="test_001", source_plugin="test_unit")
    bus.publish(test_event)

    # 3. 等待处理完成
    await bus.wait_until_complete()

    # 4. 断言验证
    assert len(received_events) == 1
    assert received_events[0].event_id == "test_001"