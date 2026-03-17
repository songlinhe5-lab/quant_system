import json
import os

import pytest
import asyncio
import pandas as pd
from unittest.mock import MagicMock, patch
from src.core.models import FillEvent, OrderEvent, ActionType, AccountSyncEvent, OrderState, OrderUpdateEvent
from src.plugins.brokers.futu_broker import FutuBroker, FutuDealHandler, OrderUpdateHandler, align_hk_tick_size
from futu import (
    TradeOrderHandlerBase,
    TrdSide)


@pytest.fixture
async def futu_broker(event_bus, system_context):
    """
    🌟 核心改进：为所有可能被定时任务调用的方法提供默认的“合规元组”返回值
    """
    broker = FutuBroker(event_bus=event_bus, context=system_context)
    broker.on_init()
    
    # 🌟 关键：不要在 on_init 里获取 loop，要在 fixture 里显式绑定当前测试的 running_loop
    broker.loop = asyncio.get_running_loop()
    
    with patch.object(broker, '_init_futu_contexts'):
        def create_safe_mock_ctx():
            m = MagicMock()
            # 预设所有返回 RetCode, Data 结构的接口
            empty_df = pd.DataFrame()
            # 🌟 核心修复：为单测环境补齐富途 SDK 的关键必填字段，防止 Pandas 读取空列报 KeyError
            m.get_acc_list.return_value = (0, pd.DataFrame([{
                'acc_id': '12345', 
                'trd_env': 'SIMULATE', 
                'sim_acc_type': 'STOCK',
                'trdmarket_auth': 'HK,US'
            }]))
            m.accinfo_query.return_value = (0, empty_df)
            m.position_list_query.return_value = (0, empty_df)
            m.place_order.return_value = (0, empty_df)
            return m

        broker.trd_ctxs = {
            "HK": create_safe_mock_ctx(),
            "US": create_safe_mock_ctx()
        }
        await broker.startup()
        
    yield broker
    await broker.shutdown()

@pytest.mark.parametrize("price,expected", [
    (150.23, 150.20), # 100~500 档位，步长 0.1
    (550.66, 550.50), # >500 档位，步长 0.5
    (15.123, 15.12),  # <20 档位，步长 0.01
    (25.56, 25.55),   # 20~100 档位，步长 0.05
])
def test_hk_tick_size_alignment(price, expected):
    """⚔️ 压测：港股物理价位规整逻辑"""
    assert align_hk_tick_size(price) == expected
    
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
    
@pytest.mark.asyncio
async def test_order_placement_routing_hk(futu_broker):
    """
    ⚔️ 压测：发单路由与价格对齐
    验证 HK 订单是否被正确发送到 HK 上下文，并且价格经过了 TickSize 处理
    """
    order = OrderEvent(
        event_id="ORD_HK_001", signal_id="SIG_01", symbol="HK.00700",
        action=ActionType.BUY, quantity=1000, price=300.123, order_type="LIMIT"
    )
    
    # 模拟物理发单成功
    mock_df = pd.DataFrame([{"order_id": "FUTU_ORD_999"}])
    futu_broker.trd_ctxs["HK"].place_order.return_value = (0, mock_df)
    
    # 执行发单 (手动调用内部方法以绕过 asyncio.to_thread 复杂度)
    futu_broker._place_futu_order(order)
    
    # 断言：HK 上下文被调用，且价格被规整为 300.10 (300/0.1)
    args, kwargs = futu_broker.trd_ctxs["HK"].place_order.call_args
    assert kwargs["code"] == "HK.00700"
    assert kwargs["price"] == pytest.approx(300.10)
    assert kwargs["qty"] == 1000
    assert kwargs["trd_side"] == TrdSide.BUY
    
    # 验证单号映射表
    assert futu_broker.local_to_broker["ORD_HK_001"] == "FUTU_ORD_999"

@pytest.mark.asyncio
async def test_dual_engine_fallback_logic(futu_broker, event_bus):
    """
    ⚔️ 压测：双擎兜底机制 (The Ultimate Fallback)
    验证当 OrderUpdate 状态为 FILLED_ALL 时，即使 Deal 通道未响应，也能强行签发发票。
    """
    # 1. 构造模拟成交响应数据
    row_data = {
        'order_status': 'FILLED_ALL',
        'dealt_qty': 500,
        'dealt_avg_price': 150.5,
        'order_id': 'FUTU_TEST_001',
        'code': 'US.AAPL',
        'trd_side': 'BUY',
        'qty': 500,
        'price': 150.0,
        'acc_id': '998877'
    }
    df = pd.DataFrame([row_data])
    
    # 1. 订阅事件总线，用于验证“真实产生的”副作用
    captured_fills = []
    async def on_fill(ev: FillEvent): captured_fills.append(ev)
    event_bus.subscribe(FillEvent, on_fill)

    # 2. 挂载拦截器
    handler = OrderUpdateHandler(futu_broker)
    
    # 🌟 核心改进：物理级拦截 C++ 基类方法，彻底根治 Mock 导致的 Python 假死
    # 直接修改 futu 模块的类属性，确保 super() 被精准拦截
    original_on_recv = TradeOrderHandlerBase.on_recv_rsp
    TradeOrderHandlerBase.on_recv_rsp = MagicMock(return_value=(0, df))
    
    try:
        # 2. 触发 Handler (不再 Mock 掉 loop.call_soon_threadsafe)
        handler.on_recv_rsp(None)
        
        # 🌟 3. 核心断言：给异步循环一点时间，让 call_soon_threadsafe 真正执行
        # 这比检查 Mock 的 call_args 强一万倍，因为它验证了业务闭环！
        await asyncio.sleep(0.1)
        
        assert len(captured_fills) == 1, "❌ 兜底引擎未能成功发布 FillEvent"
        assert captured_fills[0].order_id == "FUTU_TEST_001"
        assert 'FUTU_TEST_001' in futu_broker.processed_fallback_orders
        
    finally:
        TradeOrderHandlerBase.on_recv_rsp = original_on_recv
        
@pytest.mark.asyncio
async def test_order_placement_routing_us_sell(futu_broker):
    """
    ⚔️ 压测：美股卖出路由测试
    验证 US 标的是否正确路由，且跳过港股价位规整。
    """
    order_id = "ORD_US_SELL_001"
    order = OrderEvent(
        event_id=order_id, 
        signal_id="SIG_02", 
        symbol="US.TSLA",
        action=ActionType.SELL, 
        quantity=10, 
        price=250.123, 
        order_type="LIMIT"
    )
    
    mock_df = pd.DataFrame([{"order_id": "FUTU_US_999"}])
    futu_broker.trd_ctxs["US"].place_order.return_value = (0, mock_df)
    
    # 执行发单
    futu_broker._place_futu_order(order)
    
    # 断言
    args, kwargs = futu_broker.trd_ctxs["US"].place_order.call_args
    assert kwargs["code"] == "US.TSLA"
    # 美股不执行 align_hk_tick_size，但应保留 round(..., 3) 精度
    assert kwargs["price"] == pytest.approx(250.12, abs=1e-2)
    assert kwargs["trd_side"] == TrdSide.SELL
    
    assert futu_broker.local_to_broker.get(order_id) == "FUTU_US_999"

@pytest.mark.asyncio
async def test_order_rejection_recovery(futu_broker, event_bus):
    """
    ⚔️ 压测：订单拒绝异常处理
    验证当券商返回物理错误（如资金不足）时，系统能正确签发 REJECTED 事件。
    """
    received_updates = []
    async def catch_update(e: OrderUpdateEvent): received_updates.append(e)
    event_bus.subscribe(OrderUpdateEvent, catch_update)

    order = OrderEvent(
        event_id="ORD_FAIL_001", signal_id="S", symbol="US.TSLA",
        action=ActionType.BUY, quantity=10, price=200.0
    )
    
    # 模拟物理发单失败 (返回 -1 错误码)
    futu_broker.trd_ctxs["US"].place_order.return_value = (-1, "Insufficient Funds")
    
    # 执行发单
    futu_broker._place_futu_order(order)
    
    # 让出时间片
    await asyncio.sleep(0.01)
    
    # 断言：总线收到了拒绝通知
    assert len(received_updates) == 1
    assert received_updates[0].state == OrderState.REJECTED
    assert "Insufficient Funds" in received_updates[0].message

@pytest.mark.asyncio
async def test_deal_handler_json_probe(futu_broker):
    """
    ⚔️ 压测：成交探针落盘功能
    验证 FutuDealHandler 在收到成交时，是否真的在 logs/order 生成了 JSON 文件。
    """
    handler = FutuDealHandler(futu_broker)
    deal_id = "DEAL_PROBE_999"
    row = pd.Series({
        'code': 'HK.00700', 'price': 300.0, 'qty': 100, 
        'order_id': '123', 'deal_id': deal_id, 'trd_side': 'BUY'
    })
    
    # 执行物理落盘方法 (内部的 call_soon_threadsafe 将由真实 loop 处理，不会挂起)
    handler._dispatch_fill(row)
    
    # 断言文件是否存在
    log_path = os.path.join(os.getcwd(), "logs", "order", f"{deal_id}.json")
    assert os.path.exists(log_path), f"❌ 探针未能物理落盘: {log_path}"
    
    try:
        with open(log_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            assert data['code'] == 'HK.00700'
    finally:
        # 必须物理删除测试产生的文件
        if os.path.exists(log_path):
            os.remove(log_path)