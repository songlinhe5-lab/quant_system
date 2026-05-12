from fastapi import FastAPI, Header, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import List
import logging
import aiosqlite
import os
from pathlib import Path

# 初始化日志与 FastAPI 应用
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("DataPump")
app = FastAPI(title="Quant Empire Internal Bridge - Qlib Gateway")

# 建议通过环境变量读取 Token，这里提供默认兜底
INTERNAL_SECRET_TOKEN = os.getenv("QE_SECURE_TOKEN", "QE_SECURE_TOKEN_2026_X9A8B")

# 动态定位到正确的系统级数据库路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB_PATH = os.path.join(PROJECT_ROOT, "data", "quant_system.db")
DB_PATH = os.getenv("QE_DB_PATH", DEFAULT_DB_PATH)

class QlibSignal(BaseModel):
    symbol: str = Field(..., description="股票代码, 如 US.AAPL")
    ai_score: float = Field(..., ge=0.0, le=1.0, description="Qlib 预测胜率/Alpha Score")
    trade_date: str = Field(..., description="交易日, 格式 YYYY-MM-DD")

async def verify_token(x_internal_token: str = Header(...)):
    """网关鉴权层：拦截未经授权的公网探测"""
    if x_internal_token != INTERNAL_SECRET_TOKEN:
        logger.warning(f"Unauthorized access attempt with token: {x_internal_token}")
        raise HTTPException(status_code=403, detail="Forbidden")
    return x_internal_token

@app.post("/api/v1/qlib/push_signals")
async def receive_qlib_signals(signals: List[QlibSignal], token: str = Depends(verify_token)):
    """
    接收来自 Mac mini 的 Top3 信号，并落盘至本地 SQLite (qlib_daily_alpha)
    """
    logger.info(f"Received {len(signals)} signals from Mac mini compute node.")
    
    # 幂等写入数据库
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS qlib_daily_alpha (symbol TEXT, ai_score REAL, trade_date TEXT, PRIMARY KEY(symbol, trade_date))"
        )
        
        for sig in signals:
            await db.execute(
                """
                INSERT INTO qlib_daily_alpha (symbol, ai_score, trade_date) 
                VALUES (?, ?, ?) 
                ON CONFLICT(symbol, trade_date) DO UPDATE SET ai_score=excluded.ai_score
                """,
                (sig.symbol, sig.ai_score, sig.trade_date)
            )
        await db.commit()
        
    return {"status": "success", "count": len(signals), "message": "Signals persisted successfully."}