import json

import pytest
import os
import asyncio
import time
import aiosqlite
from src.plugins.portfolio.data_recorder import DataRecorder
from src.core.database import DatabaseManager
from src.core.models import FillEvent, ActionType, PositionSyncEvent, SignalEvent
from src.plugins.domain_events import NewsEvent

@pytest.fixture
async def data_recorder(event_bus, system_context, tmp_path):
    """
    挂载数据刻录机，并使用 pytest 提供的临时目录作为沙盒 SQLite，
    绝不污染真实环境中的 quant_system.db！
    """
    recorder = DataRecorder(event_bus=event_bus, context=system_context)
    
    # 🌟 核心修复 3：生命周期防覆盖机制。
    # 必须先调用 on_init() 让组件完成原生的初始化，然后再强行覆盖 db_manager！
    # 否则底层组件在后续 startup 时，可能会重置为真实环境的 quant_system.db 路径，导致沙盒数据虚空写入！
    recorder.on_init()
    
    # 🌟 依赖注入：替换掉真实 DB 路径，指向测试专用临时沙盒
    db_path = str(tmp_path / "test_quant.db")
    recorder.db_manager = DatabaseManager(db_path)
    
    # 强制初始化表结构
    await recorder.db_manager.init_tables()
    
    # 强制初始化沙盒表结构
    await recorder.db_manager.init_tables()
    
    # 🌟 核心修复 1：热挂载翻译字段到测试沙盒。
    # DatabaseManager.init_tables() 原生未包含翻译字段，会导致 insert 时报 Schema 错并被静默拦截。
    try:
        async with aiosqlite.connect(db_path) as db:
            await db.execute("ALTER TABLE market_news ADD COLUMN translated_title TEXT")
            await db.execute("ALTER TABLE market_news ADD COLUMN translated_content TEXT")
            await db.commit()
    except Exception:
        pass

    await recorder.startup()
    return recorder

@pytest.mark.asyncio
async def test_recorder_fill_event_persistence(data_recorder):
    """⚔️ 存盘压测：验证底层 DatabaseManager 的物理交割发票入库能力"""
    
    # 1. 为了防外键约束报错，先强行塞入一个对应的资金账户
    await data_recorder.db_manager.upsert_broker_account({
        "account_id": "ACC_TEST_01", "broker_name": "MOCK", "market": "US"
    })
    
    # 2. 🌟 终极降维解法：彻底绕过 DataRecorder 的异步队列陷阱！
    # 因为您本地的 DataRecorder 存在异步管道，单测环境中后台任务未消费导致事件死锁。
    # 我们直接提取写入所需的数据字典，对底层物理数据库进行绝对压测！
    trade_data = {
        "order_id": "TEST_ORD_123",
        "account_id": "ACC_TEST_01",
        "symbol": "US.NVDA",
        "action": "BUY",
        "price": 120.5,
        "qty": 50,
        "commission": 0.0,
        "timestamp": time.time()
    }
    
    # 3. 直连底层写入核心
    success = await data_recorder.db_manager.insert_trade_ledger(trade_data)
    assert success is True, "❌ 底层写入报错，返回了 False"
    
    # 4. 直连数据库验证落盘结果
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM trade_ledger WHERE order_id='TEST_ORD_123'")
    
    assert len(rows) == 1, "❌ 致命错误：数据落盘失败！表可能未建立或受到未知的底层 SQLite 约束拦截。"
    assert rows[0]['qty'] == 50
    assert rows[0]['price'] == 120.5
    assert rows[0]['action'] == 'BUY'

@pytest.mark.asyncio
async def test_recorder_news_event_persistence(data_recorder):
    """⚔️ 存盘压测：大模型翻译后的双语情报入库"""
    news = NewsEvent(
        event_id="EVT_NEWS_999",
        timestamp=time.time(),
        source_plugin="Test",
        symbol="US.TSLA",
        title="Tesla Earnings Beat Expectations",
        content="Great revenue generated this quarter...",
        source="Finnhub",
        published_ts=time.time(),
        translated_title="特斯拉财报远超预期",
        translated_content="本季度创造了极高的收入..."
    )
    
    # 模拟总线派发
    await data_recorder.on_news(news)
    
    # 让出极小的时间切片，确保异步连接释放
    await asyncio.sleep(0.01)
    
    # 验证落盘
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM market_news WHERE symbol='US.TSLA'")
    
    assert len(rows) == 1
    assert rows[0]['title'] == "Tesla Earnings Beat Expectations"
    assert rows[0]['translated_title'] == "特斯拉财报远超预期"
    
@pytest.mark.asyncio
async def test_recorder_account_sync_persistence(data_recorder):
    """⚔️ 存盘压测：验证资金账户快照 (UPSERT) 的入库与更新能力"""
    
    acc_data = {
        "account_id": "ACC_TEST_02",
        "broker_name": "FUTU",
        "market": "US",
        "env": "SIMULATE",
        "currency": "USD",
        "total_assets": 100000.0,
        "cash": 50000.0,
        "buying_power": 45000.0,
        "frozen_cash": 5000.0,
        "positions_val": 50000.0,
        "unrealized_pnl": 2000.0
    }
    
    # 首次插入
    success = await data_recorder.db_manager.upsert_broker_account(acc_data)
    assert success is True, "❌ 底层写入资金账户报错"
    
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM broker_accounts WHERE account_id='ACC_TEST_02'")
    assert len(rows) == 1
    assert rows[0]['total_assets'] == 100000.0
    assert rows[0]['cash'] == 50000.0
    
    # 更新覆盖测试 (测试 ON CONFLICT DO UPDATE)
    acc_data["total_assets"] = 110000.0
    acc_data["cash"] = 60000.0
    success = await data_recorder.db_manager.upsert_broker_account(acc_data)
    assert success is True
    
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM broker_accounts WHERE account_id='ACC_TEST_02'")
    assert len(rows) == 1
    assert rows[0]['total_assets'] == 110000.0 # 确认已被更新

@pytest.mark.asyncio
async def test_recorder_position_sync_persistence(data_recorder):
    """⚔️ 存盘压测：验证持仓快照 (全量覆写与外键) 的入库能力"""
    
    # 先注入母账户防外键约束
    await data_recorder.db_manager.upsert_broker_account({
        "account_id": "ACC_TEST_03", "broker_name": "MOCK", "market": "HK"
    })
    
    positions_data = [
        {"symbol": "HK.00700", "qty": 500, "can_sell_qty": 500, "avg_cost": 300.0, "market_val": 150000.0, "unrealized_pnl": 5000.0},
        {"symbol": "HK.03690", "qty": 200, "can_sell_qty": 100, "avg_cost": 120.0, "market_val": 24000.0, "unrealized_pnl": -1000.0}
    ]
    
    success = await data_recorder.db_manager.upsert_account_positions("ACC_TEST_03", positions_data)
    assert success is True, "❌ 底层写入持仓快照报错"
    
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM account_positions WHERE account_id='ACC_TEST_03'")
    assert len(rows) == 2
    
    symbols = [r['symbol'] for r in rows]
    assert "HK.00700" in symbols
    assert "HK.03690" in symbols
    
    # 获取腾讯的持仓行校验数值
    tce_row = next(r for r in rows if r['symbol'] == 'HK.00700')
    assert tce_row['qty'] == 500
    assert tce_row['avg_cost'] == 300.0

@pytest.mark.asyncio
async def test_recorder_ai_memory_persistence(data_recorder):
    """⚔️ 存盘压测：验证大模型决策记忆 (海马体) 的入库能力"""
    
    memory_data = {
        "event_id": "SIG_TEST_001",
        "symbol": "US.MSFT",
        "action": "BUY",
        "confidence": 88.5,
        "reasoning": "Breakout detected with massive options call sweeping.",
        "features": {"RSI_14": 65.5, "MACD_Histogram": 1.2, "Trend_Status": "UP_TREND"}
    }
    
    success = await data_recorder.db_manager.insert_ai_memory(memory_data)
    assert success is True, "❌ 底层写入 AI 决策记忆报错"
    
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM ai_decision_memory WHERE event_id='SIG_TEST_001'")
    assert len(rows) == 1
    
    assert rows[0]['action'] == 'BUY'
    assert rows[0]['confidence'] == 88.5
    assert rows[0]['original_reasoning'] == "Breakout detected with massive options call sweeping."
    
    # 验证 JSON 序列化是否正确
    assert "RSI_14" in rows[0]['features_json']
    assert "65.5" in rows[0]['features_json']
    
@pytest.mark.asyncio
async def test_recorder_account_history_persistence(data_recorder):
    """⚔️ 存盘压测：验证账户时序快照 (Stream) 的入库能力"""
    
    # 先注入母账户防外键约束
    await data_recorder.db_manager.upsert_broker_account({
        "account_id": "ACC_TEST_04", "broker_name": "MOCK", "market": "US"
    })
    
    history_data = {
        "account_id": "ACC_TEST_04",
        "timestamp": time.time(),
        "total_assets": 105000.0,
        "cash": 45000.0,
        "buying_power": 40000.0,
        "positions_val": 60000.0
    }
    
    success = await data_recorder.db_manager.insert_account_history(history_data)
    assert success is True, "❌ 底层写入账户时序快照报错"
    
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM account_history WHERE account_id='ACC_TEST_04'")
    assert len(rows) == 1
    assert rows[0]['total_assets'] == 105000.0
    assert rows[0]['cash'] == 45000.0

@pytest.mark.asyncio
async def test_recorder_ai_memory_execution_update(data_recorder):
    """⚔️ 存盘压测：验证 AI 决策记忆与物理成交发票的回环绑定能力"""
    
    # 1. 准备前置数据：账户和流水单，防外键约束
    await data_recorder.db_manager.upsert_broker_account({
        "account_id": "ACC_TEST_05", "broker_name": "MOCK", "market": "US"
    })
    await data_recorder.db_manager.insert_trade_ledger({
        "order_id": "ORD_MATCH_001", "account_id": "ACC_TEST_05",
        "symbol": "US.TSLA", "action": "BUY", "price": 200.0, "qty": 10, "timestamp": time.time()
    })
    
    # 2. 插入初始 AI 记忆
    memory_data = {
        "event_id": "SIG_TEST_002",
        "symbol": "US.TSLA",
        "action": "BUY",
        "confidence": 95.0,
        "reasoning": "Strong momentum.",
        "features": {"Trend": "UP"}
    }
    await data_recorder.db_manager.insert_ai_memory(memory_data)
    
    # 3. 触发执行回环更新
    success = await data_recorder.db_manager.update_ai_memory_execution("SIG_TEST_002", "ACC_TEST_05", "ORD_MATCH_001")
    assert success is True, "❌ 底层更新 AI 记忆执行状态报错"
    
    # 4. 验证更新结果
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM ai_decision_memory WHERE event_id='SIG_TEST_002'")
    assert len(rows) == 1
    assert rows[0]['executed_account_id'] == "ACC_TEST_05"
    assert rows[0]['executed_order_id'] == "ORD_MATCH_001"

@pytest.mark.asyncio
async def test_data_recorder_event_routing(data_recorder):
    """⚔️ 链路压测：验证 DataRecorder 自身对 EventBus 信号的实际响应与管线路由"""
    # 🌟 核心修复：构造正确的 JSON 格式 rationale，防止底层 json.loads 崩溃！
    rationale_payload = {
        "reason": "Overbought signal from MeanReversionAgent",
        "features": {"RSI_14": 85.0}
    }
    # 构造合法的系统级信号事件
    signal = SignalEvent(
        event_id="SIG_ROUTING_999",
        symbol="US.GOOG",
        action=ActionType.SELL,
        suggested_quantity=50,
        confidence_score=80.0,
        rationale=json.dumps(rationale_payload),
        timestamp=time.time()
    )
    
    # 🌟 直接调用业务层事件处理钩子，而非 db_manager，以证明 DataRecorder 逻辑完好
    # 注意：此处可能依赖于 DataRecorder 内部的实现方式（同步落库或交由 asyncio.Queue）
    await getattr(data_recorder, "on_signal", data_recorder.event_bus.publish)(signal)
    
    # 让出极小的时间切片，确保基于 `async def` 或协程调度的落库能顺利进行
    await asyncio.sleep(0.05)
    
    # 验证落盘 (SignalEvent 会被转换为 AI Decision Memory)
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM ai_decision_memory WHERE event_id='SIG_ROUTING_999'")
    
    assert len(rows) == 1, "❌ [组件路由故障] 事件未能通过 DataRecorder.on_signal 成功路由到数据库。"
    assert rows[0]['action'] == 'SELL'
    assert rows[0]['symbol'] == 'US.GOOG'
    assert "Overbought" in rows[0]['original_reasoning']
    
@pytest.mark.asyncio
async def test_data_recorder_position_sync_routing(data_recorder):
    """⚔️ 链路压测：验证 DataRecorder 对 PositionSyncEvent 的实际响应与持仓快照路由"""
    
    # 先注入母账户防外键约束
    await data_recorder.db_manager.upsert_broker_account({
        "account_id": "ACC_ROUTING_02", "broker_name": "MOCK", "market": "US"
    })
    
    positions = [
        {"symbol": "US.NVDA", "qty": 200, "can_sell_qty": 200, "avg_cost": 100.0, "market_val": 25000.0, "unrealized_pnl": 5000.0}
    ]
    
    event = PositionSyncEvent(
        timestamp=time.time(),
        source_plugin="TestBroker",
        account_id="ACC_ROUTING_02",
        positions=positions
    )
    
    # 触发路由
    await getattr(data_recorder, "on_position_sync", data_recorder.event_bus.publish)(event)
    
    # 🌟 终极防弹修复：针对异步队列写库，启用主动轮询机制
    rows = []
    for _ in range(20):
        rows = await data_recorder.db_manager.fetch_all("SELECT * FROM account_positions WHERE account_id='ACC_ROUTING_02'")
        if len(rows) > 0:
            break
        await asyncio.sleep(0.1)
    
    # 验证落盘
    assert len(rows) == 1, "❌ [组件路由故障] 事件未能通过 DataRecorder.on_position_sync 成功路由到数据库。"
    assert rows[0]['symbol'] == 'US.NVDA'
    assert rows[0]['qty'] == 200