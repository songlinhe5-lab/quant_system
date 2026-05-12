import pytest
import asyncio
from src.core.models import ActionType, FillEvent, OrderEvent
from src.plugins.domain_events import OrderRequestEvent, PortfolioRiskEvent
from src.plugins.execution.risk_pipeline import RiskPipeline

class MockPortfolio:
    """伪造极速内存账本"""
    def __init__(self):
        self.assets = 100000.0
        self.cash = 100000.0
    @property
    def global_total_assets(self) -> float: return self.assets
    @property
    def global_buying_power(self) -> float: return self.cash
    def get_global_symbol_qty(self, symbol: str) -> int: return 0

@pytest.fixture
async def risk_pipeline(event_bus, system_context):
    # 挂载伪造的内存账本
    system_context.portfolio = MockPortfolio()
    # 手动注入系统手数配置，确保有足够的标的
    system_context.config["system"] = {"lot_sizes": {"US.AAPL": 1, "US.MSFT": 1, "HK.00700": 100}}
    system_context.config["plugin_configs"]["RiskPipeline"] = {
        "daily_drawdown_limit": -0.05,
        "portfolio_var_limit": 0.10,
        "max_symbol_weight": 0.25,
        "cooldown_seconds": 0 # 测试环境取消冷却
    }
    
    pipeline = RiskPipeline(event_bus=event_bus, context=system_context)
    pipeline.on_init()
    await pipeline.startup()
    return pipeline


@pytest.mark.asyncio
async def test_pipeline_kill_switch_integration(risk_pipeline, event_bus):
    """⚔️ 链路压测：验证从 FillEvent 触发净值更新到拔网线拦截的完整闭环"""
    emitted_orders = []
    # 🌟 核心修复：使用 async def 替代 lambda，防止 "NoneType can't be used in await"
    async def catch_order(e: OrderEvent):
        emitted_orders.append(e)
    event_bus.subscribe(OrderEvent, catch_order)

    # 1. 模拟开盘净值对齐：首先触发一笔成交，确立基准 100,000
    fill = FillEvent(order_id="INIT", symbol="US.AAPL", action=ActionType.BUY, 
                     filled_quantity=0, filled_price=0, timestamp=0)
    await risk_pipeline._on_fill_update(fill)
    assert risk_pipeline.start_assets_of_day == 100000.0

    # 2. 模拟盘中净值腰斩：总资产从 100k 跌至 90k (-10%)
    risk_pipeline.context.portfolio.assets = 90000.0
    await risk_pipeline._on_fill_update(fill) # 触发重算
    assert risk_pipeline.current_daily_pnl_pct == pytest.approx(-0.10)

    # 3. 尝试下单：由于回撤 (-10%) 超过阈值 (-5%)，必须拦截
    req = OrderRequestEvent(symbol="US.TSLA", action=ActionType.BUY, current_price=200.0, 
                             target_weight=0.0, confidence=100.0)
    req.quantity = 10
    await risk_pipeline._handle_order_request(req)
    
    await asyncio.sleep(0.02)
    assert len(emitted_orders) == 0, "❌ 拔网线机制失效！回撤超标时竟然允许发单。"

@pytest.mark.asyncio
async def test_pipeline_var_calculation_logic(risk_pipeline):
    """⚔️ 算法压测：验证内部 VaR 估算公式的物理有效性"""
    # 场景：100k 总资产，50k 现金，50k 风险敞口。
    # 简单 VaR = 50k * 2%(波) * 1.65(z) = 1650 元
    risk_pipeline.context.portfolio.assets = 100000.0
    risk_pipeline.context.portfolio.cash = 50000.0
    
    var_val = risk_pipeline._calculate_simple_var()
    assert var_val == pytest.approx(1650.0)

@pytest.mark.asyncio
async def test_pipeline_var_threshold_blocking(risk_pipeline, event_bus):
    """⚔️ 链路压测：当 VaR 占比过高时拦截发单"""
    emitted_orders = []
    async def catch_order(e: OrderEvent):
        emitted_orders.append(e)
    event_bus.subscribe(OrderEvent, catch_order)
    
    # 🌟 核心修复：通过配置项重新加载规则，使 1% 的阈值生效
    risk_pipeline.context.config["plugin_configs"]["RiskPipeline"]["portfolio_var_limit"] = 0.01
    risk_pipeline.on_init() # 重新生成带有 0.01 阈值的规则实例

    # 制造极端风险敞口场景：
    # 100k 总资产中，95k 全是股票 (Risky)，5k 现金。
    # 此时估算 VaR = 95000 * 0.02 * 1.65 = 3135 元。
    # VaR 占比 = 3135 / 100000 = 3.1%，配置阈值为 1%（为了触发拦截）
    risk_pipeline.var_limit = 0.01 
    risk_pipeline.context.portfolio.assets = 100000.0
    risk_pipeline.context.portfolio.cash = 5000.0
    
    req = OrderRequestEvent(symbol="US.AAPL", action=ActionType.BUY, current_price=150.0, 
                             target_weight=0.0, confidence=100.0)
    req.quantity = 1
    await risk_pipeline._handle_order_request(req)
    
    await asyncio.sleep(0.02)
    assert len(emitted_orders) == 0, "❌ VaR 拦截器未生效。"

@pytest.mark.asyncio
async def test_risk_pipeline_normal_flow(risk_pipeline, event_bus):
    """⚔️ 回归测试：正常状态下的订单应顺利签发"""
    emitted_orders = []
    event_bus.subscribe(OrderEvent, lambda e: emitted_orders.append(e))

    risk_pipeline.current_daily_pnl_pct = 0.0 # 无回撤
    risk_pipeline.var_limit = 0.50           # 极宽的 VaR 限制
    
    req = OrderRequestEvent(symbol="US.MSFT", action=ActionType.BUY, current_price=100.0, 
                             target_weight=0.0, confidence=90.0)
    req.quantity = 10
    req.limit_price = 100.0
    
    await risk_pipeline._handle_order_request(req)
    await asyncio.sleep(0.01)
    
    assert len(emitted_orders) == 1
    assert emitted_orders[0].symbol == "US.MSFT"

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
    
    # 🌟 核心修复：为了通过集中度检查，将总资产设高，并将集中度阈值临时放开至 100%
    risk_pipeline.context.portfolio.assets = 2000000.0 # 200万总资产
    risk_pipeline.context.portfolio.cash = 100000.0    # 但实际可用现金只有 10万
    risk_pipeline.context.config["plugin_configs"]["RiskPipeline"]["max_symbol_weight"] = 1.0
    risk_pipeline.on_init() 
    
    risk_pipeline.context.lot_sizes = {"US.MSFT": 100}

    # 更换标的为 US.MSFT，防止与上一个测试撞车触发 60 秒发单冷却
    req = OrderRequestEvent(symbol="US.MSFT", action=ActionType.BUY, current_price=150.0,
                             target_weight=0.0, confidence=90.0)
    req.quantity = 10000
    
    await risk_pipeline._handle_order_request(req)
    
    await asyncio.sleep(0.02)

    assert len(emitted_orders) == 1
    assert emitted_orders[0].quantity == 600
    assert emitted_orders[0].symbol == "US.MSFT"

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
    
@pytest.mark.asyncio
async def test_pipeline_portfolio_risk_broadcast(risk_pipeline, event_bus):
    """⚔️ 链路压测：验证风控引擎能否定期广播组合 VaR 风险事件以触发保护伞"""
    emitted_risk_events = []
    async def catch_risk(e: PortfolioRiskEvent):
        emitted_risk_events.append(e)
    event_bus.subscribe(PortfolioRiskEvent, catch_risk)

    # 设定 100k 资产，20k 现金 (即 80k 敞口暴露)
    # VaR 估算 = 80000 * 0.02 * 1.65 = 2640. 占比为 2.64%
    risk_pipeline.context.portfolio.assets = 100000.0
    risk_pipeline.context.portfolio.cash = 20000.0 
    
    # 主动触发单次保护伞风控广播 (在实盘中由 _risk_monitor_loop 每分钟自动触发)
    risk_pipeline._broadcast_risk_event()
    
    await asyncio.sleep(0.02)
    assert len(emitted_risk_events) == 1, "❌ 风险事件未成功广播到总线"
    assert emitted_risk_events[0].var_ratio == pytest.approx(0.0264)
    assert emitted_risk_events[0].portfolio_var == pytest.approx(2640.0)