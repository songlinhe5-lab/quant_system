import pytest
import asyncio
from unittest.mock import MagicMock, patch, AsyncMock
from src.core.models import ProviderStatusEvent, ConnectionStatus
from src.plugins.domain_events import SubscribeRequestEvent
from src.plugins.gateway.market_data_gateway import MarketDataGateway

@pytest.fixture
async def market_gateway(event_bus, system_context):
    """
    挂载行情路由网关，并 Mock 掉底层的行情提供商插件
    🌟 修复点：显式注入 plugin_id 并确保方法均为 AsyncMock
    """
    gateway = MarketDataGateway(event_bus=event_bus, context=system_context)
    
    def create_mock_provider(plugin_id):
        """物理级 Mock 构造器：确保符合网关 v6.0 的侦测契约"""
        p = MagicMock()
        p.plugin_id = plugin_id  # 🌟 关键：防止网关报“幽灵舰队”错误
        p.subscribe = AsyncMock()
        p.unsubscribe = AsyncMock()
        p.subscribe_news = AsyncMock() # 🌟 关键：防止 create_task 报错 non-coroutine
        p.fetch_history = AsyncMock(return_value=[]) 
        p.fetch_fundamentals = AsyncMock(return_value={})
        return p
    
    # 模拟系统内注册的各种行情源插件
    system_context.plugins = {
        "FinnhubMarketProvider": create_mock_provider("FinnhubMarketProvider"),
        "FutuMarketProvider": create_mock_provider("FutuMarketProvider"),
        "YFinanceMarketProvider": create_mock_provider("YFinanceMarketProvider"),
        "NewsPump": create_mock_provider("NewsPump")
    }
    
    gateway.on_init()
    
    # 🌟 预设物理状态：假设所有源在测试开始时都已连通
    for p_name in system_context.plugins:
        gateway.provider_statuses[p_name] = ConnectionStatus.CONNECTED
    
    await gateway.startup()
    yield gateway
    await gateway.shutdown()

@pytest.mark.asyncio
async def test_gateway_initial_subscription_logic(market_gateway, event_bus):
    """
    ⚔️ 压测：初始订阅与路由抢占逻辑
    场景：网关收到 HK.00700 订阅请求。此时 Futu 处于 CONNECTED，YFinance 也处于 CONNECTED。
    断言：根据优先级，HK 标的必须仅路由给 Futu，不应发给备用源 YFinance。
    """
    # 1. 预设提供商状态
    market_gateway.provider_statuses["FutuMarketProvider"] = ConnectionStatus.CONNECTED
    market_gateway.provider_statuses["YFinanceMarketProvider"] = ConnectionStatus.CONNECTED
    
    # 2. 发射订阅请求
    req = SubscribeRequestEvent(symbols=["HK.00700"])
    await market_gateway.on_subscribe_request(req)
    
    # 给异步任务一点点执行时间
    await asyncio.sleep(0.05)
    
    # 3. 验证路由决策：Futu 必须收到 subscribe，YFinance 不动
    futu = market_gateway.context.plugins["FutuMarketProvider"]
    yfin = market_gateway.context.plugins["YFinanceMarketProvider"]
    
    futu.subscribe.assert_called()
    yfin.subscribe.assert_not_called()

@pytest.mark.asyncio
async def test_gateway_failover_routing(market_gateway, event_bus):
    """
    ⚔️ 压测：主备容灾自动切换 (Failover)
    场景：HK.00700 正在由 Futu 承载。突然收到事件：Futu 状态变为 ERROR，YFinance 处于 CONNECTED。
    断言：网关必须自动从 Futu 卸载标的，并将其热拔插至 YFinance。
    """
    # 1. 建立初始状态 (Futu 在跑)
    market_gateway.active_symbols.add("HK.00700")
    market_gateway.provider_statuses["FutuMarketProvider"] = ConnectionStatus.CONNECTED
    market_gateway.provider_statuses["YFinanceMarketProvider"] = ConnectionStatus.CONNECTED
    # 初始化一次分配
    await market_gateway._rebalance_routing()
    
    futu = market_gateway.context.plugins["FutuMarketProvider"]
    yfin = market_gateway.context.plugins["YFinanceMarketProvider"]
    futu.subscribe.reset_mock()
    yfin.subscribe.reset_mock()
    
    # 2. 模拟物理断线事件：Futu 崩了
    status_evt = ProviderStatusEvent(
        provider_name="FutuMarketProvider", 
        status=ConnectionStatus.ERROR
    )
    await market_gateway.on_provider_status(status_evt)
    
    # 3. 断言：Futu 执行了 unsubscribe，YFinance 接管了 subscribe
    futu.unsubscribe.assert_called_with(["HK.00700"])
    yfin.subscribe.assert_called_with(["HK.00700"])

@pytest.mark.asyncio
async def test_gateway_news_broadcast_routing(market_gateway, event_bus):
    """
    ⚔️ 压测：非结构化情报流全域广播
    场景：网关收到新标的订阅。
    断言：不同于行情流的互斥路由，情报流必须广播给所有具备 subscribe_news 能力的插件。
    """
    # 准备 Mock
    news_pump = market_gateway.context.plugins["NewsPump"]
    news_pump.subscribe_news.reset_mock() # 🌟 关键：清除 startup 导致的调用计数
    
    # 发射订阅
    req = SubscribeRequestEvent(symbols=["US.AAPL"])
    await market_gateway.on_subscribe_request(req)
    
    # 给异步任务一点点执行时间（情报广播是 create_task 发出的）
    await asyncio.sleep(0.05)
    
    # 🌟 修复断言：改为检查参数内容，而不是死磕调用次数（防范重平衡触发的多次调用）
    news_pump.subscribe_news.assert_called()
    last_args = news_pump.subscribe_news.call_args[0][0]
    assert "US.AAPL" in last_args

@pytest.mark.asyncio
async def test_us_market_priority_routing(market_gateway):
    """
    ⚔️ 压测：美股多源优先级路由 (v6.4 双梯队逻辑验证)
    验证优先级：Finnhub(1) > YFinance(2)
    """
    # 1. 彻底初始化运行环境
    market_gateway.active_symbols.clear()
    market_gateway.provider_allocations = {name: set() for name in market_gateway.streaming_providers}
    
    finnhub = market_gateway.streaming_providers["FinnhubMarketProvider"]
    yfin = market_gateway.streaming_providers["YFinanceMarketProvider"]
    
    finnhub.subscribe.reset_mock()
    yfin.subscribe.reset_mock()

    # 2. 模拟状态：Finnhub (ERROR) | YFinance (CONNECTED)
    # 根据 v6.4 逻辑，Finnhub 会被 Tier 1 和 Tier 2 排除。任务必须给 YFinance。
    await market_gateway.on_provider_status(ProviderStatusEvent(
        provider_name="FinnhubMarketProvider", status=ConnectionStatus.ERROR
    ))
    await market_gateway.on_provider_status(ProviderStatusEvent(
        provider_name="YFinanceMarketProvider", status=ConnectionStatus.CONNECTED
    ))
    
    # 3. 注入目标标的
    market_gateway.active_symbols.add("US.NVDA")
    
    # 4. 执行重平衡并等待异步副作用
    await market_gateway._rebalance_routing()
    await asyncio.sleep(0.05)
    
    # 5. 断言
    # Finnhub 阵亡，不应被调用
    finnhub.subscribe.assert_not_called()
    # YFinance 作为次优但健康的节点，必须承接
    yfin.subscribe.assert_called()
    assert "US.NVDA" in market_gateway.provider_allocations["YFinanceMarketProvider"]

    # --- 场景 2：Finnhub 恢复至 DISCONNECTED (进入第二梯队) ---
    # 此时 Tier 1 无 Finnhub，但 Tier 1 有 YFinance (CONNECTED)。
    # 根据逻辑，Tier 1 找到 YFinance 就会 break，Finnhub 依然没戏。
    finnhub.subscribe.reset_mock()
    yfin.subscribe.reset_mock()
    
    await market_gateway.on_provider_status(ProviderStatusEvent(
        provider_name="FinnhubMarketProvider", status=ConnectionStatus.DISCONNECTED
    ))
    await market_gateway._rebalance_routing()
    await asyncio.sleep(0.05)
    
    finnhub.subscribe.assert_not_called()
    assert "US.NVDA" in market_gateway.provider_allocations["YFinanceMarketProvider"]

    # --- 场景 3：Finnhub 彻底上线 (CONNECTED) ---
    # Finnhub 重新夺回 Tier 1 顺位。
    await market_gateway.on_provider_status(ProviderStatusEvent(
        provider_name="FinnhubMarketProvider", status=ConnectionStatus.CONNECTED
    ))
    await market_gateway._rebalance_routing()
    await asyncio.sleep(0.05)
    
    # Finnhub 夺回任务
    finnhub.subscribe.assert_called()
    assert "US.NVDA" in market_gateway.provider_allocations["FinnhubMarketProvider"]
    # YFinance 任务被移除
    assert "US.NVDA" not in market_gateway.provider_allocations["YFinanceMarketProvider"]