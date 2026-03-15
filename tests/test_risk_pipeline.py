import pytest
import asyncio
from src.core.models import ActionType, OrderEvent
from src.plugins.domain_events import OrderRequestEvent
from src.plugins.risk.risk_pipeline import RiskPipeline

class MockPortfolio:
    """伪造极速内存账本"""
    @property
    def global_total_assets(self) -> float: return 100000.0
    @property
    def global_buying_power(self) -> float: return 100000.0
    def get_global_symbol_qty(self, symbol: str) -> int: 
        if symbol == "HK.00700": return 500  # 假设有500股腾讯
        return 0

@pytest.fixture
async def risk_pipeline(event_bus, system_context):
    # 挂载伪造的内存账本
    system_context.portfolio = MockPortfolio()
    # 手动注入系统手数配置，确保有足够的标的
    system_context.config["system"] = {"lot_sizes": {"US.AAPL": 1, "US.MSFT": 1, "HK.00700": 100}}
    
    pipeline = RiskPipeline(event_bus=event_bus, context=system_context)
    pipeline.on_init()
    await pipeline.startup()
    return pipeline

@pytest.mark.asyncio
async def test_risk_pipeline_approval(risk_pipeline, event_bus):
    """⚔️ 风控压测：资金充足且合规的正常订单，必须签发物理 OrderEvent"""
    emitted_orders = []
    
    # 使用安全的异步回调监听事件
    async def catch_order(e: OrderEvent):
        emitted_orders.append(e)
    event_bus.subscribe(OrderEvent, catch_order)

    req = OrderRequestEvent(
        symbol="US.AAPL", action=ActionType.BUY, target_weight=0.0,
        confidence=90.0, current_price=150.0
    )
    req.quantity = 10
    # 🌟 核心修复：显式赋予 limit_price，防止 getattr() 获取到 dataclass 的默认值 None
    req.limit_price = 150.0 
    
    await risk_pipeline._handle_order_request(req)
    
    await asyncio.sleep(0.01) # 保证异步事件落袋

    assert len(emitted_orders) == 1
    assert emitted_orders[0].quantity == 10
    assert emitted_orders[0].price == 150.0  # 这里的断言现在将完美通过
    assert emitted_orders[0].action == ActionType.BUY

@pytest.mark.asyncio
async def test_risk_pipeline_smart_sizing(risk_pipeline, event_bus):
    """⚔️ 风控压测：资金不足时的智能降配"""
    emitted_orders = []
    
    async def catch_order(e: OrderEvent):
        emitted_orders.append(e)
    event_bus.subscribe(OrderEvent, catch_order)

    # 更换标的为 US.MSFT，防止与上一个测试撞车触发 60 秒发单冷却
    req = OrderRequestEvent(
        symbol="US.MSFT", action=ActionType.BUY, target_weight=0.0,
        confidence=90.0, current_price=150.0
    )
    req.quantity = 10000
    req.limit_price = 150.0
    await risk_pipeline._handle_order_request(req)
    
    await asyncio.sleep(0.01)

    assert len(emitted_orders) == 1, "❌ 订单被拦截，未能发射！请检查是否触发了频率限制或资金拦截。"
    # 100000 / 150 = 666.66，应被智能规整为 666 股签发
    assert emitted_orders[0].quantity == 666
    assert emitted_orders[0].price == 150.0

@pytest.mark.asyncio
async def test_risk_pipeline_naked_short_rejection(risk_pipeline, event_bus):
    """⚔️ 风控压测：严禁裸卖空"""
    emitted_orders = []
    
    async def catch_order(e: OrderEvent):
        emitted_orders.append(e)
    event_bus.subscribe(OrderEvent, catch_order)

    # 账本里没有 NVDA，试图做空
    req = OrderRequestEvent(
        symbol="US.NVDA", action=ActionType.SELL, target_weight=0.0,
        confidence=90.0, current_price=150.0
    )
    req.quantity = 10
    req.limit_price = 150.0
    await risk_pipeline._handle_order_request(req)
    
    await asyncio.sleep(0.01)

    # 断言：风控引擎直接熔断，绝对不会向外发射 OrderEvent
    assert len(emitted_orders) == 0

@pytest.mark.asyncio
async def test_risk_pipeline_portfolio_offline(risk_pipeline, event_bus, system_context):
    """⚔️ 灾难压测：资管中心离线，必须无条件拒绝任何交易"""
    emitted_orders = []
    
    async def catch_order(e: OrderEvent):
        emitted_orders.append(e)
    event_bus.subscribe(OrderEvent, catch_order)

    # 强行拔掉资管网关
    system_context.portfolio = None
    
    # 更换标的防拦截混淆
    req = OrderRequestEvent(
        symbol="US.META", action=ActionType.BUY, target_weight=0.0,
        confidence=90.0, current_price=150.0
    )
    req.quantity = 10
    req.limit_price = 150.0
    await risk_pipeline._handle_order_request(req)
    
    await asyncio.sleep(0.01)

    # 断言：必须拦截
    assert len(emitted_orders) == 0