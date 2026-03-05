import pytest
import asyncio
import os
from unittest.mock import Mock, patch, MagicMock

from src.core.event_bus import EventBus
from src.core.models import StockEntity, TickEvent
from src.plugins.providers.openbb_provider import OpenBBProvider
from src.plugins.providers.openbb_router import ProviderRouter

@pytest.fixture
def provider_setup():
    """测试环境夹具 (Fixture)：初始化总线与带状态的 Router"""
    mock_bus = Mock(spec=EventBus)
    mock_context = Mock()
    
    # 实例化 Provider
    provider = OpenBBProvider(mock_bus, mock_context)
    
    # 使用专门的测试状态文件，避免污染生产环境的熔断记录
    test_state_path = "data/test_circuit_breaker.json"
    if os.path.exists(test_state_path):
        os.remove(test_state_path)
        
    provider.router = ProviderRouter(state_path=test_state_path)
    return provider, mock_bus

@pytest.mark.asyncio
async def test_network_failure_and_fallback(provider_setup):
    """
    测试用例：模拟主力数据源网络断开或报错，验证系统能否成功平滑降级到备用数据源。
    """
    provider, mock_bus = provider_setup
    symbol = "AAPL"

    # 1. 构造 Mock 返回值（模拟兜底源 YFinance 成功返回的数据）
    mock_success_result = MagicMock()
    mock_success_result.model_dump.return_value = {"close": 150.50, "volume": 10000}
    mock_success_response = MagicMock()
    mock_success_response.results = [mock_success_result]

    # 2. 定义拦截器逻辑 (Side Effect)
    # 当 asyncio.to_thread 被调用时，这个函数会接管执行
    def mock_to_thread_behavior(func, *args, **kwargs):
        provider_name = kwargs.get('provider')
        
        if provider_name == "fmp":
            # 模拟 FMP 遭遇网络断线或 402 欠费
            raise ConnectionError("HTTP 402 Payment Required: FMP Network Disconnected")
        elif provider_name == "yfinance":
            # 模拟 YFinance 成功接管
            return mock_success_response
        return None

    # 3. 执行测试：打桩 asyncio.to_thread 和 router.get_priority_stack
    with patch('asyncio.to_thread', side_effect=mock_to_thread_behavior):
        # 强制指定路由顺序，确保先试 fmp，再试 yfinance
        with patch.object(provider.router, 'get_priority_stack', return_value=['fmp', 'yfinance']):
            
            # 🚀 触发被测方法
            entities = await provider.fetch_details([symbol])

    # 4. 断言验证 (Assertions)
    
    # 验证 A：最终是否成功拿到了实体？(降级成功)
    assert len(entities) == 1
    assert entities[0].symbol == symbol
    assert entities[0].price == 150.50

    # 验证 B：熔断器是否准确捕获了 FMP 的异常并将其拉黑？
    assert "fmp" in provider.router._circuit_breakers, "FMP 应该被加入熔断黑名单"

    # 验证 C：EventBus 是否正确发布了来自备用源的 TickEvent？
    mock_bus.publish.assert_called_once()
    published_event = mock_bus.publish.call_args[0][0]
    assert isinstance(published_event, TickEvent)
    assert "OBB-yfinance" in published_event.source_plugin, "事件的来源标记必须是兜底的 yfinance"

    print("✅ 单测通过：网络断开异常抛出与平滑降级机制完美运行！")