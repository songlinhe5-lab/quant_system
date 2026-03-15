import pytest
from src.core.event_bus import EventBus
from src.core.context import SystemContext

@pytest.fixture
async def event_bus():
    """提供一个干净的、隔离的事件总线实例"""
    return EventBus()

@pytest.fixture
def system_context():
    """提供一个基础的全局上下文环境"""
    ctx = SystemContext(config={
        "plugin_configs": {
            "MemoryPortfolio": {}
        }
    })
    # Mock 系统参数
    ctx.lot_sizes = {"US.AAPL": 1, "HK.00700": 100}
    return ctx