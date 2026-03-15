import pytest
import asyncio
from src.core.models import (
    AccountSyncEvent, OrderEvent, ActionType, OrderState, 
    OrderUpdateEvent, FillEvent
)
from src.plugins.portfolio.mem_portfolio import MemoryPortfolio

@pytest.fixture
async def portfolio(event_bus, system_context):
    """初始化并挂载一个干净的 MemoryPortfolio"""
    p = MemoryPortfolio(event_bus, system_context)
    p.on_init()
    await p.startup()
    return p

@pytest.mark.asyncio
async def test_limit_order_slip_fill_unfreeze(portfolio):
    """
    ⚔️ 极限场景压测：限价单滑点成交的资金精确解冻
    场景：账户有 10000 元。挂单限价 100 元买入 10 股 (冻结 1000 元)。
    实际成交：狗屎运，以 90 元成交。
    断言：只扣除 900 元及手续费，原来冻结的 1000 元必须全额释放，Buying Power 恢复正确。
    """
    # 1. 注入初始绝对真理 (10,000 现金)
    await portfolio.on_account_sync(AccountSyncEvent(
        account_data={"account_id": "TEST_ACC", "cash": 10000.0, "total_assets": 10000.0}
    ))
    
    assert portfolio.global_buying_power == 10000.0
    assert portfolio.account_data.get("frozen_cash", 0.0) == 0.0

    # 2. 提交限价单：10 股 @ 100.0
    order_id = "ORD_SLIP_TEST_01"
    order_event = OrderEvent(
        event_id=order_id, signal_id="SIG_01", symbol="US.AAPL",
        action=ActionType.BUY, quantity=10, price=100.0, order_type="LIMIT"
    )
    await portfolio.on_order_submitted(order_event)

    # 断言：完美冻结了 1000 元
    assert portfolio.account_data["frozen_cash"] == 1000.0
    assert portfolio.global_buying_power == 9000.0
    assert portfolio.order_price_cache[order_id] == 100.0 # 缓存了初始报价

    # 3. 发生滑点成交：10 股 @ 90.0
    fill_event = FillEvent(
        order_id=order_id, symbol="US.AAPL", action=ActionType.BUY,
        filled_quantity=10, filled_price=90.0
    )
    await portfolio.on_fill(fill_event)

    # 4. 终极断言清算结果
    # 实际花费: 90 * 10 = 900。加上极少的手续费(约 1.35)。
    # frozen_cash 必须清零！
    assert portfolio.account_data["frozen_cash"] == 0.0
    # 现金应约为: 10000 - 900 - fee = ~9098.65
    assert 9090.0 < portfolio.account_data["cash"] < 9100.0 
    assert 9090.0 < portfolio.global_buying_power < 9100.0
    assert portfolio.positions["US.AAPL"] == 10

@pytest.mark.asyncio
async def test_order_rejection_unfreeze(portfolio):
    """
    ⚔️ 异常场景压测：券商拒单导致的全额解冻
    """
    # 注入资金
    await portfolio.on_account_sync(AccountSyncEvent(
        account_data={"account_id": "TEST_ACC", "cash": 5000.0, "total_assets": 5000.0}
    ))

    # 发单买入
    order_event = OrderEvent(
        event_id="ORD_REJECT_01", signal_id="SIG", symbol="HK.00700",
        action=ActionType.BUY, quantity=100, price=40.0
    )
    await portfolio.on_order_submitted(order_event)
    assert portfolio.account_data["frozen_cash"] == 4000.0

    # 收到拒单信号
    update_event = OrderUpdateEvent(
        account_id="TEST_ACC", order_id="ORD_REJECT_01", symbol="HK.00700",
        action=ActionType.BUY, state=OrderState.REJECTED,
        filled_quantity=0, total_quantity=100, order_price=40.0
    )
    await portfolio.on_order_update(update_event)

    # 断言：冻结资金全额退还
    assert portfolio.account_data["frozen_cash"] == 0.0
    assert portfolio.global_buying_power == 5000.0