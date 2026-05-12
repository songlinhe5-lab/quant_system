import os
import pytest
import aiosqlite
from fastapi.testclient import TestClient

# 在导入模块前注入测试环境变量
os.environ["QE_SECURE_TOKEN"] = "TEST_TOKEN_123"
os.environ["QE_DB_PATH"] = "test_qlib_fusion.db"

from src.api.qlib_gateway import app
from src.core.decision.dynamic_pool import DynamicDecisionPoolLoader

client = TestClient(app)

@pytest.fixture(autouse=True)
async def setup_test_db():
    """测试前准备临时数据库，测试后销毁"""
    db_path = os.environ["QE_DB_PATH"]
    async with aiosqlite.connect(db_path) as db:
        # 模拟创建 Qlib 信号表
        await db.execute("CREATE TABLE IF NOT EXISTS qlib_daily_alpha (symbol TEXT, ai_score REAL, trade_date TEXT, PRIMARY KEY(symbol, trade_date))")
        # 模拟创建底层持仓表
        await db.execute("CREATE TABLE IF NOT EXISTS account_positions (acc_id TEXT, symbol TEXT, qty REAL, position_side TEXT)")
        await db.commit()
        
    yield
    
    # 清理现场
    if os.path.exists(db_path):
        os.remove(db_path)

def test_gateway_auth_rejection():
    """⚔️ 网关压测：非法 Token 拦截"""
    response = client.post(
        "/api/v1/qlib/push_signals", 
        json=[{"symbol": "US.AAPL", "ai_score": 0.9, "trade_date": "2026-04-08"}],
        headers={"X-Internal-Token": "WRONG_HACKER_TOKEN"}
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Forbidden"

def test_gateway_push_signals_success():
    """⚔️ 网关压测：合法信号写入落盘"""
    payload = [
        {"symbol": "US.NVDA", "ai_score": 0.95, "trade_date": "2026-04-08"},
        {"symbol": "US.AAPL", "ai_score": 0.88, "trade_date": "2026-04-08"}
    ]
    response = client.post(
        "/api/v1/qlib/push_signals", 
        json=payload, 
        headers={"X-Internal-Token": "TEST_TOKEN_123"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["count"] == 2

@pytest.mark.asyncio
async def test_dynamic_pool_fusion_logic():
    """⚔️ 决策池压测：进攻信号与防守持仓的完美去重融合"""
    db_path = os.environ["QE_DB_PATH"]
    
    async with aiosqlite.connect(db_path) as db:
        # 1. 模拟 Qlib 给出了 AAPL 和 MSFT 的进攻信号
        await db.execute("INSERT OR REPLACE INTO qlib_daily_alpha VALUES ('US.AAPL', 0.92, '2026-04-08')")
        await db.execute("INSERT OR REPLACE INTO qlib_daily_alpha VALUES ('US.MSFT', 0.85, '2026-04-08')")
        
        # 2. 模拟账户当前持有 TSLA 和 AAPL (AAPL 是交集)
        await db.execute("INSERT INTO account_positions VALUES ('TEST_ACC', 'US.TSLA', 100, 'LONG')")
        await db.execute("INSERT INTO account_positions VALUES ('TEST_ACC', 'US.AAPL', 50, 'LONG')")
        await db.commit()
        
    loader = DynamicDecisionPoolLoader(db_path=db_path)
    pool = await loader.build_dynamic_decision_pool("2026-04-08", "TEST_ACC")
    
    symbols = [s["symbol"] for s in pool]
    
    # 验证 1: 必须包含 AAPL, MSFT, TSLA，共 3 只票，完成去重
    assert len(symbols) == 3
    assert "US.AAPL" in symbols
    assert "US.MSFT" in symbols
    assert "US.TSLA" in symbols
    
    # 验证 2: 作为交集的 AAPL 必须继承来自 Qlib 的高分进攻特征 (0.92) 而不是底仓的 0.0
    aapl_record = next(s for s in pool if s["symbol"] == "US.AAPL")
    assert aapl_record["qlib_score"] == 0.92
    
    # 验证 3: 纯防守底仓 TSLA 应该分数为 0.0
    tsla_record = next(s for s in pool if s["symbol"] == "US.TSLA")
    assert tsla_record["qlib_score"] == 0.0