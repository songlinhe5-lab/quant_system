import pytest
import asyncio
import pandas as pd
from unittest.mock import MagicMock, patch
from src.core.models import OrderEvent, ActionType, AccountSyncEvent
from src.plugins.brokers.futu_broker import FutuBroker

@pytest.fixture
async def futu_broker(event_bus, system_context):
    """
    🌟 核心改进：为所有可能被定时任务调用的方法提供默认的“合规元组”返回值
    """
    broker = FutuBroker(event_bus=event_bus, context=system_context)
    broker.on_init()
    
    with patch.object(broker, '_init_futu_contexts'):
        def create_safe_mock_ctx():
            m = MagicMock()
            # 预设所有返回 RetCode, Data 结构的接口
            empty_df = pd.DataFrame()
            m.get_acc_list.return_value = (0, pd.DataFrame([{'acc_id': '12345'}]))
            m.accinfo_query.return_value = (0, empty_df)
            m.order_list_query.return_value = (0, empty_df)
            m.position_list_query.return_value = (0, empty_df)
            m.place_order.return_value = (0, empty_df)
            return m

        broker.trd_ctxs = {
            "HK": create_safe_mock_ctx(),
            "US": create_safe_mock_ctx()
        }
        broker.loop = asyncio.get_running_loop()
        await broker.startup()
        
    yield broker
    await broker.shutdown()

@pytest.mark.asyncio
async def test_account_sync_parsing_safety(futu_broker, event_bus):
    """⚔️ 压测：对账逻辑的解压安全性"""
    # 注入测试数据
    acc_df = pd.DataFrame([{
        'total_assets': 200000.0, 'cash': 80000.0, 'power': 75000.0, 'currency': 'USD'
    }])
    futu_broker.trd_ctxs["US"].accinfo_query.return_value = (0, acc_df)
    
    # 即使后台任务在跑，手动触发同步不应崩溃
    futu_broker._sync_account_and_positions(target_market="US")
    await asyncio.sleep(0.01)

@pytest.mark.asyncio
async def test_active_orders_sync_safety(futu_broker):
    """⚔️ 压测：活跃订单同步的解压安全性"""
    # 模拟返回一个空订单列表的正确元组格式
    futu_broker.trd_ctxs["HK"].order_list_query.return_value = (0, pd.DataFrame())
    
    # 触发同步逻辑，验证是否会抛出 ValueError
    futu_broker._sync_active_orders()
    assert True # 到达此处说明未崩溃