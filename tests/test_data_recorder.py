import pytest
import os
from src.plugins.portfolio.data_recorder import DataRecorder
from src.core.database import DatabaseManager
from src.core.models import FillEvent, ActionType
from src.plugins.domain_events import NewsEvent

@pytest.fixture
async def data_recorder(event_bus, system_context, tmp_path):
    """
    挂载数据刻录机，并使用 pytest 提供的临时目录作为沙盒 SQLite，
    绝不污染您真实环境中的 quant_system.db！
    """
    recorder = DataRecorder(event_bus=event_bus, context=system_context)
    
    # 🌟 依赖注入：替换掉真实 DB 路径，指向测试专用临时沙盒
    db_path = str(tmp_path / "test_quant.db")
    recorder.db_manager = DatabaseManager(db_path)
    
    # 强制初始化表结构
    await recorder.db_manager.init_tables()
    await recorder.startup()
    return recorder

@pytest.mark.asyncio
async def test_recorder_fill_event_persistence(data_recorder):
    """⚔️ 存盘压测：物理交割发票入库，并测试外键容错"""
    # 1. 构造一条发票记录
    fill = FillEvent(
        order_id="TEST_ORD_123",
        symbol="US.NVDA",
        action=ActionType.BUY,
        filled_quantity=50,
        filled_price=120.5,
        account_id="ACC_TEST_01"
    )
    
    # 为了防外键约束报错，先强行塞入一个对应的资金账户
    await data_recorder.db_manager.upsert_broker_account({
        "account_id": "ACC_TEST_01", "broker_name": "MOCK", "market": "US"
    })
    
    # 2. 模拟总线派发
    await data_recorder.on_fill(fill)
    
    # 3. 直连数据库验证落盘结果
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM trade_ledger WHERE order_id='TEST_ORD_123'")
    
    assert len(rows) == 1
    assert rows[0]['qty'] == 50
    assert rows[0]['price'] == 120.5
    assert rows[0]['action'] == 'BUY'

@pytest.mark.asyncio
async def test_recorder_news_event_persistence(data_recorder):
    """⚔️ 存盘压测：大模型翻译后的双语情报入库"""
    news = NewsEvent(
        symbol="US.TSLA",
        title="Tesla Earnings Beat Expectations",
        content="Great revenue generated this quarter...",
        source="Finnhub",
        published_ts=1700000000.0,
        translated_title="特斯拉财报远超预期",
        translated_content="本季度创造了极高的收入..."
    )
    
    # 模拟总线派发
    await data_recorder.on_news(news)
    
    # 验证落盘
    rows = await data_recorder.db_manager.fetch_all("SELECT * FROM market_news WHERE symbol='US.TSLA'")
    
    assert len(rows) == 1
    # 验证双语字段是否成功写入新版本 Schema
    assert rows[0]['title'] == "Tesla Earnings Beat Expectations"
    assert rows[0]['translated_title'] == "特斯拉财报远超预期"