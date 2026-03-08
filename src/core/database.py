import os
import logging
import aiosqlite
from typing import Any, List, Tuple

logger = logging.getLogger("database")

class DatabaseManager:
    """全异步双擎数据库管理器：承载精确财务账本与 AI 进化记忆"""
    def __init__(self, db_path: str = "data/quant_system.db"):
        self.db_path = db_path
        self.conn = None
        # 确保数据目录存在
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    async def startup(self):
        """点火数据库引擎，校验并挂载核心数据表"""
        logger.info(f"💾 正在挂载本地时空数据库: {self.db_path} ...")
        self.conn = await aiosqlite.connect(self.db_path)
        # 开启行级日志与外键支持，提升并发写入性能与数据安全性
        await self.conn.execute("PRAGMA journal_mode=WAL;")
        await self.conn.execute("PRAGMA foreign_keys=ON;")
        
        await self._create_tables()
        logger.info("🟢 数据库连接已打通，AI 记忆海马体与财务主账本已就绪。")

    async def shutdown(self):
        """安全释放数据库连接，确保数据完全落盘"""
        if self.conn:
            await self.conn.close()
            logger.info("💾 数据库引擎已安全关闭，所有突触记忆已封存落盘。")

    async def _create_tables(self):
        if self.conn is None:
            return
        """
        初始化核心表结构。
        这里预留了完美的维度，确保未来的 RAG (检索增强生成) 和自我反思能够无缝接入。
        """
        # ==========================================
        # 1. 资金净值切片表 (用于渲染曲线图与计算回撤)
        # ==========================================
        await self.conn.execute("""
            CREATE TABLE IF NOT EXISTS account_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                total_assets REAL NOT NULL,
                cash REAL NOT NULL,
                positions_value REAL NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ==========================================
        # 2. 交易流水绝对账本 (防篡改的单据凭证)
        # ==========================================
        await self.conn.execute("""
            CREATE TABLE IF NOT EXISTS trade_ledger (
                order_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                action TEXT NOT NULL,
                price REAL NOT NULL,
                qty INTEGER NOT NULL,
                commission REAL DEFAULT 0.0,
                timestamp REAL NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ==========================================
        # 3. AI 决策突触记忆表 (大模型的进化基石)
        # ==========================================
        await self.conn.execute("""
            CREATE TABLE IF NOT EXISTS ai_decision_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT UNIQUE NOT NULL,    -- 关联当时的 SignalEvent ID
                symbol TEXT NOT NULL,
                action TEXT NOT NULL,             -- BUY/SELL/HOLD
                confidence REAL,                  -- AI 潜意识置信度
                market_context TEXT,              -- JSON 格式: 记录当时的均线、动量、激增比等切片
                original_reasoning TEXT NOT NULL, -- 💡 AI 当时思考的原话 (思维链)
                
                -- 盘后复盘与自我进化预留字段
                trade_order_id TEXT,              -- 如果最终成交了，外键关联 trade_ledger
                pnl_percentage REAL,              -- 盘后结算的该笔决策实际盈亏
                post_reflection TEXT,             -- "裁判AI" 盘后给出的无情批判
                lesson_extracted TEXT,            -- 提炼出的通用交易法则 (如: 缩量不追高)
                lesson_embedding BLOB,            -- 🌟 终极伏笔: 为未来的 sqlite-vec 向量检索预留的高维数组槽位
                
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 提交建表事务
        await self.conn.commit()

    # ==========================================
    # 异步底层 CRUD 接口
    # ==========================================
    async def execute(self, sql: str, parameters: tuple = ()) -> None:
        """执行非查询类 SQL (INSERT/UPDATE/DELETE)"""
        if not self.conn:
            raise RuntimeError("数据库引擎未启动")
        await self.conn.execute(sql, parameters)
        await self.conn.commit()

    async def fetch_all(self, sql: str, parameters: tuple = ()) -> List[aiosqlite.Row]:
        """执行查询类 SQL (SELECT) 并获取全部结果"""
        if not self.conn:
            raise RuntimeError("数据库引擎未启动")
        self.conn.row_factory = aiosqlite.Row # 允许通过列名访问数据
        async with self.conn.execute(sql, parameters) as cursor:
            rows = await cursor.fetchall()
            return list(rows)