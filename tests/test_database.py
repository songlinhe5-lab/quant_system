import pytest
import os
import json
import aiosqlite
from src.core.database import DatabaseManager

@pytest.fixture
async def db_manager(tmp_path):
    """
    🌟 利用 pytest 的 tmp_path 构造一个独立的、一次性的临时沙盒数据库。
    绝不污染实盘或回测的 quant_system.db 数据。
    """
    db_path = str(tmp_path / "test_quant_core.db")
    manager = DatabaseManager(db_path)
    await manager.init_tables()
    return manager

@pytest.mark.asyncio
async def test_init_tables_and_hot_patching(tmp_path):
    """⚔️ 压测：数据库初始化与表结构完整性"""
    db_path = str(tmp_path / "test_init.db")
    manager = DatabaseManager(db_path)
    await manager.init_tables()
    assert os.path.exists(db_path)
    
    # 验证 7 张核心表是否全部被成功创建
    tables = await manager.fetch_all("SELECT name FROM sqlite_master WHERE type='table';")
    table_names = [t['name'] for t in tables]
    
    expected_tables = [
        'broker_accounts', 'account_positions', 'trade_ledger',
        'account_history', 'ai_decision_memory', 'market_news', 'system_telemetry'
    ]
    for table in expected_tables:
        assert table in table_names, f"❌ 缺失关键表: {table}"

@pytest.mark.asyncio
async def test_broker_accounts_crud(db_manager):
    """⚔️ 压测：资金账户表 (Upsert) 字段级核验"""
    data = {
        "account_id": "ACC_001",
        "broker_name": "Futu",
        "market": "US",
        "env": "SIMULATE",
        "currency": "USD",
        "total_assets": 100000.50,
        "cash": 50000.25,
        "buying_power": 45000.0,
        "frozen_cash": 5000.25,
        "positions_val": 50000.0,
        "unrealized_pl": 1500.75
    }
    
    # 1. 测试 Insert
    res = await db_manager.upsert_broker_account(data)
    assert res is True
    
    rows_broker = await db_manager.fetch_all("SELECT * FROM broker_accounts WHERE acc_id='ACC_001'")
    assert len(rows_broker) == 1
    row_b = rows_broker[0]
    assert row_b["acc_id"] == "ACC_001"
    assert row_b["trd_env"] == "SIMULATE"
    
 # 🌟 验证 account_funds 附属资金表结构
    rows_fund = await db_manager.fetch_all("SELECT * FROM account_funds WHERE acc_id='ACC_001'")
    assert len(rows_fund) == 1
    row_f = rows_fund[0]
    
    # 精确断言资金数值
    assert row_f["currency"] == "USD"
    assert row_f["total_assets"] == 100000.50
    assert row_f["cash"] == 50000.25
    assert row_f["frozen_cash"] == 5000.25
    assert row_f["updated_at"] is not None

    # 2. 测试 Upsert 冲突覆盖机制
    data["total_assets"] = 120000.0
    data["frozen_cash"] = 0.0
    await db_manager.upsert_broker_account(data)
    
    rows_fund2 = await db_manager.fetch_all("SELECT * FROM account_funds WHERE acc_id='ACC_001'")
    assert len(rows_fund2) == 1
    assert rows_fund2[0]["total_assets"] == 120000.0
    assert rows_fund2[0]["frozen_cash"] == 0.0

@pytest.mark.asyncio
async def test_account_positions_crud(db_manager):
    """⚔️ 压测：实时持仓表批量覆盖更新"""
    acc_id = "ACC_002"
    # 🌟 V6.5 修复：使用 cost_price 而不是 avg_cost
    positions = [
        {
            "symbol": "US.AAPL", "qty": 100, "can_sell_qty": 80,
            "cost_price": 150.5, "avg_cost": 150.5, 
            "market_val": 16000.0, "unrealized_pl": 950.0
        },
        {
            "symbol": "HK.00700", "qty": 500, "can_sell_qty": 500,
            "cost_price": 300.0, "avg_cost": 300.0, 
            "market_val": 155000.0, "unrealized_pl": 5000.0
        }
    ]
    res = await db_manager.upsert_account_positions(acc_id, positions)
    assert res is True
    
    rows = await db_manager.fetch_all(f"SELECT * FROM account_positions WHERE acc_id='{acc_id}' ORDER BY symbol")
    assert len(rows) == 2
    
    # 核验港股持仓所有字段
    hk = rows[0]
    assert hk["symbol"] == "HK.00700"
    assert hk["qty"] == 500
    assert hk["can_sell_qty"] == 500
    assert hk["cost_price"] == 300.0
    assert hk["market_val"] == 155000.0
    assert hk["unrealized_pl"] == 5000.0

    # 核验美股持仓所有字段
    us = rows[1]
    assert us["symbol"] == "US.AAPL"
    assert us["qty"] == 100
    assert us["can_sell_qty"] == 80
    assert us["cost_price"] == 150.5
    assert us["market_val"] == 16000.0
    assert us["unrealized_pl"] == 950.0

@pytest.mark.asyncio
async def test_trade_ledger_crud(db_manager):
    """⚔️ 压测：交割流水表物理落盘"""
    data = {
        "order_id": "ORD_12345",
        "account_id": "ACC_003",
        "symbol": "US.TSLA",
        "action": "BUY",
        "price": 200.5,
        "qty": 50,
        "commission": 1.25,
        "timestamp": 1700000000.0
    }
    res = await db_manager.insert_trade_ledger(data)
    assert res is True
    
    rows = await db_manager.fetch_all("SELECT * FROM trade_ledger WHERE order_id='ORD_12345'")
    assert len(rows) == 1
    row = rows[0]
    
    # 精确核对 8 项交易属性
    assert row["order_id"] == "ORD_12345"
    assert row["account_id"] == "ACC_003"
    assert row["symbol"] == "US.TSLA"
    assert row["action"] == "BUY"
    assert row["price"] == 200.5
    assert row["qty"] == 50
    assert row["commission"] == 1.25
    assert row["timestamp"] == 1700000000.0

@pytest.mark.asyncio
async def test_account_history_crud(db_manager):
    """⚔️ 压测：历史净值快照时序写入"""
    data = {
        "account_id": "ACC_004",
        "timestamp": 1700000000.0,
        "total_assets": 500000.0,
        "cash": 100000.0,
        "buying_power": 90000.0,
        "positions_val": 400000.0
    }
    res = await db_manager.insert_account_history(data)
    assert res is True
    
    rows = await db_manager.fetch_all("SELECT * FROM account_history WHERE account_id='ACC_004'")
    assert len(rows) == 1
    row = rows[0]
    
    assert row["account_id"] == "ACC_004"
    assert row["timestamp"] == 1700000000.0
    assert row["total_assets"] == 500000.0
    assert row["cash"] == 100000.0
    assert row["buying_power"] == 90000.0
    assert row["positions_val"] == 400000.0

@pytest.mark.asyncio
async def test_ai_decision_memory_crud(db_manager):
    """⚔️ 压测：AI 决策海马体读写及执行回环绑定"""
    # 🌟 修复：直接利用 DB 要求的最真实的字段
    data = {
        "event_id": "EVT_AI_001",
        "symbol": "US.MSFT",
        "action": "SELL",
        "confidence": 85.5,
        "reasoning": "RSI Overbought",
        "original_reasoning": "RSI Overbought",
        "features": {"RSI_14": 80.5, "Trend": "DOWN"}, # 🌟 新增：兼容底层自动 dumps 的逻辑
        "features_json": json.dumps({"RSI_14": 80.5, "Trend": "DOWN"}),
        "timestamp": 1700000000.0,
        "translated_reasoning": ""
    }
    
    # 1. 测试意向插入
    res = await db_manager.insert_ai_memory(data)
    assert res is True
    
    rows = await db_manager.fetch_all("SELECT * FROM ai_decision_memory WHERE event_id='EVT_AI_001'")
    assert len(rows) == 1
    row = rows[0]
    
    assert row["event_id"] == "EVT_AI_001"
    assert row["symbol"] == "US.MSFT"
    assert row["action"] == "SELL"
    assert row["confidence"] == 85.5
    assert row["original_reasoning"] == "RSI Overbought"
    assert "RSI_14" in row["features_json"]
    assert "80.5" in row["features_json"]
    
    # 未执行时应为 NULL
    assert row["executed_account_id"] is None
    assert row["executed_order_id"] is None
    
    # 2. 测试执行回环更新 (Execution Linkage)
    res2 = await db_manager.update_ai_memory_execution("EVT_AI_001", "ACC_EXE_001", "ORD_EXE_001")
    assert res2 is True
    
    rows2 = await db_manager.fetch_all("SELECT * FROM ai_decision_memory WHERE event_id='EVT_AI_001'")
    assert rows2[0]["executed_account_id"] == "ACC_EXE_001"
    assert rows2[0]["executed_order_id"] == "ORD_EXE_001"

@pytest.mark.asyncio
async def test_market_news_crud(db_manager):
    """⚔️ 压测：双轨新闻表与 UNIQUE 约束静默冲突测试"""
    data = {
        "symbol": "US.GOOGL",
        "title": "Google launches new AI",
        "content": "DeepMind releases new model.",
        "translated_title": "谷歌发布新AI",
        "translated_content": "DeepMind发布新模型。",
        "source": "Reuters",
        "published_ts": 1700000000.0
    }
    
    # 测试常规写入
    res = await db_manager.insert_market_news(data)
    assert res is True
    
    rows = await db_manager.fetch_all("SELECT * FROM market_news WHERE symbol='US.GOOGL'")
    assert len(rows) == 1
    row = rows[0]
    
    assert row["symbol"] == "US.GOOGL"
    assert row["title"] == "Google launches new AI"
    assert row["content"] == "DeepMind releases new model."
    assert row["translated_title"] == "谷歌发布新AI"
    assert row["translated_content"] == "DeepMind发布新模型。"
    assert row["source"] == "Reuters"
    assert row["published_ts"] == 1700000000.0
    
    # 测试重复新闻的 IGNORE 静默忽略机制 (不会引发 Exception 崩溃)
    res2 = await db_manager.insert_market_news(data)
    assert res2 is True
    
    # 数据总数仍然为 1
    rows2 = await db_manager.fetch_all("SELECT * FROM market_news WHERE symbol='US.GOOGL'")
    assert len(rows2) == 1

@pytest.mark.asyncio
async def test_system_telemetry_crud(db_manager):
    """⚔️ 压测：系统级遥测大盘时序写入 (修复版)"""
    
    # 🌟 核心修复 1：将 api_latency 拆分为 net_latency 和 proc_latency
    data = {
        "timestamp": 1700000000.0,
        "source_plugin": "TestMonitor",
        "cpu_usage": 45.2,
        "ram_usage": 60.5,
        "net_latency_ms": 0.100,    # 模拟网络延迟 100ms
        "proc_latency_ms": 0.025,   # 模拟处理延迟 25ms
        "queue_size": 5,
        "disk_usage": 50.0,
        "active_tasks": 10,
        "uptime_sec": 3600.0
    }
    
    res = await db_manager.insert_system_telemetry(data)
    assert res is True
    
    rows = await db_manager.fetch_all("SELECT * FROM system_telemetry ORDER BY id DESC LIMIT 1")
    assert len(rows) == 1
    row = rows[0]
    
    assert row["timestamp"] == 1700000000.0
    assert row["cpu_usage"] == 45.2
    assert row["ram_usage"] == 60.5
    
    # 🌟 核心修复 2：更新断言以匹配新的双维度字段
    assert row["net_latency_ms"] == 0.100
    assert row["proc_latency_ms"] == 0.025
    assert row["queue_size"] == 5