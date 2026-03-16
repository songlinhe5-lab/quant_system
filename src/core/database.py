import logging
import aiosqlite
import sqlite3
import os
import json
from typing import Dict, List, Any

logger = logging.getLogger("DatabaseManager")

class DatabaseManager:
    """
    量化系统全局数据库管家 (v5.5 自愈容错版)
    采用 DAO 模式，包含自动建表 (自举) 能力、所有 CRUD 操作、防并发锁死(WAL)与基因级自愈。
    """
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    # ==========================================
    # 🏗️ 数据库初始化自举 (Self-Bootstrap)
    # ==========================================
    async def init_tables(self):
        """
        初始化数据库表结构。如果表不存在则自动创建。
        建议在 main.py 系统启动的极早期调用此方法。
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                # 🌟 核心提速与防锁：开启 WAL (Write-Ahead Logging) 模式，极大降低并发情况下的锁死概率
                await db.execute("PRAGMA journal_mode=WAL;")
                
                # 1. 资金账户表 (State)
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS broker_accounts (
                        account_id TEXT PRIMARY KEY,
                        broker_name TEXT NOT NULL,
                        market TEXT NOT NULL,
                        env TEXT NOT NULL,
                        currency TEXT NOT NULL,
                        total_assets REAL DEFAULT 0.0,
                        cash REAL DEFAULT 0.0,
                        buying_power REAL DEFAULT 0.0,
                        frozen_cash REAL DEFAULT 0.0,
                        positions_val REAL DEFAULT 0.0,
                        unrealized_pnl REAL DEFAULT 0.0,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # 2. 资金账户持仓表 (State)
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS account_positions (
                        account_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        qty INTEGER NOT NULL,
                        can_sell_qty INTEGER NOT NULL,
                        avg_cost REAL NOT NULL,
                        market_val REAL DEFAULT 0.0,
                        unrealized_pnl REAL DEFAULT 0.0,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (account_id, symbol),
                        FOREIGN KEY (account_id) REFERENCES broker_accounts(account_id) ON DELETE CASCADE
                    )
                """)

                # 3. 账户时序历史表 (Stream)
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS account_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        account_id TEXT NOT NULL,
                        timestamp REAL NOT NULL,
                        total_assets REAL NOT NULL,
                        cash REAL NOT NULL,
                        buying_power REAL NOT NULL,
                        positions_val REAL NOT NULL,
                        FOREIGN KEY (account_id) REFERENCES broker_accounts(account_id) ON DELETE CASCADE
                    )
                """)
                # 忽略已存在的索引报错
                try:
                    await db.execute("CREATE INDEX idx_history_acc_ts ON account_history(account_id, timestamp)")
                except Exception:
                    pass

                # 4. 交易流水表 (Stream)
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS trade_ledger (
                        order_id TEXT PRIMARY KEY,
                        account_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        action TEXT NOT NULL,
                        price REAL NOT NULL,
                        qty INTEGER NOT NULL,
                        commission REAL DEFAULT 0.0,
                        timestamp REAL NOT NULL,
                        FOREIGN KEY (account_id) REFERENCES broker_accounts(account_id)
                    )
                """)

                # 5. AI 决策记忆表 (Stream)
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS ai_decision_memory (
                        event_id TEXT PRIMARY KEY,
                        symbol TEXT NOT NULL,
                        action TEXT NOT NULL,
                        confidence REAL NOT NULL,
                        original_reasoning TEXT NOT NULL,
                        features_json TEXT,
                        executed_account_id TEXT,
                        executed_order_id TEXT,
                        lesson_extracted TEXT,
                        lesson_embedding TEXT,
                        pnl_percentage REAL,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (executed_account_id) REFERENCES broker_accounts(account_id),
                        FOREIGN KEY (executed_order_id) REFERENCES trade_ledger(order_id)
                    )
                """)
                
                # 6. 🌟 市场新闻情报表 (News Feed)
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS market_news (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        symbol TEXT NOT NULL,
                        title TEXT NOT NULL,
                        content TEXT,
                        source TEXT,
                        translated_title TEXT,
                        translated_content TEXT,
                        published_ts REAL,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(symbol, title)
                    )
                """)
                
                # 7. 🖥️ 系统级硬件遥测表
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS system_telemetry (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp REAL NOT NULL,
                        cpu_usage REAL NOT NULL,
                        ram_usage REAL NOT NULL,
                        api_latency REAL NOT NULL,
                        event_queue_size INTEGER NOT NULL,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # 🌟 自动热修复 (Hot-Patching)：静默追加旧版本遗漏的字段
                try: await db.execute("ALTER TABLE ai_decision_memory ADD COLUMN lesson_extracted TEXT")
                except Exception: pass
                try: await db.execute("ALTER TABLE market_news ADD COLUMN translated_title TEXT")
                except Exception: pass
                try: await db.execute("ALTER TABLE market_news ADD COLUMN translated_content TEXT")
                except Exception: pass
                try: await db.execute("ALTER TABLE broker_accounts ADD COLUMN frozen_cash REAL")
                except Exception: pass

                await db.commit()
                logger.debug("✅ 数据库核心表结构核对/初始化完成！")
        except Exception as e:
            # 移除了会导致全局崩溃的 raise，只打印错误，利用写库时的自愈机制兜底
            logger.error(f"❌ 数据库初始化异常: {e}", exc_info=True)

    # ==========================================
    # 🏦 State (状态表): 资金账户与真实持仓快照
    # ==========================================
    async def upsert_broker_account(self, acc_data: Dict[str, Any]) -> bool:
        sql = """
            INSERT INTO broker_accounts 
            (account_id, broker_name, market, env, currency, total_assets, cash, buying_power, frozen_cash, positions_val, unrealized_pnl, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(account_id) DO UPDATE SET
            broker_name=excluded.broker_name, market=excluded.market, env=excluded.env, currency=excluded.currency,
            total_assets=excluded.total_assets, cash=excluded.cash, buying_power=excluded.buying_power, 
            frozen_cash=excluded.frozen_cash, positions_val=excluded.positions_val, unrealized_pnl=excluded.unrealized_pnl, 
            updated_at=CURRENT_TIMESTAMP
        """
        params = (
            acc_data.get('account_id'), acc_data.get('broker_name', ''), acc_data.get('market', ''), acc_data.get('env', ''),
            acc_data.get('currency', 'USD'), acc_data.get('total_assets', 0.0), acc_data.get('cash', 0.0),
            acc_data.get('buying_power', 0.0), acc_data.get('frozen_cash', 0.0), acc_data.get('positions_val', 0.0), acc_data.get('unrealized_pnl', 0.0)
        )
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(sql, params)
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            # 🌟 基因级自愈机制：如果表不存在，当场建表并重试！
            if "no such table" in str(e).lower():
                logger.warning(f"🔧 [自愈机制] 缺失表 broker_accounts，正执行热修复...")
                await self.init_tables() 
                try:
                    async with aiosqlite.connect(self.db_path) as db:
                        await db.execute(sql, params)
                        await db.commit()
                    return True
                except Exception:
                    return False
            return False
        except Exception as e:
            logger.error(f"❌ 写入资金账户状态失败: {e}")
            return False

    async def upsert_account_positions(self, account_id: str, positions: List[Dict[str, Any]]) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("BEGIN TRANSACTION")
                await db.execute("DELETE FROM account_positions WHERE account_id = ?", (account_id,))
                
                if positions:
                    sql = """
                        INSERT INTO account_positions 
                        (account_id, symbol, qty, can_sell_qty, avg_cost, market_val, unrealized_pnl, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """
                    values = [
                        (account_id, p.get('symbol'), p.get('qty', 0), p.get('can_sell_qty', 0), 
                         p.get('avg_cost', 0.0), p.get('market_val', 0.0), p.get('unrealized_pnl', 0.0)) 
                        for p in positions
                    ]
                    await db.executemany(sql, values)
                
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            return False
        except Exception as e:
            logger.error(f"❌ 批量写入持仓快照失败: {e}")
            return False

    # ==========================================
    # 🌊 Stream (流水表): 时序快照、交易凭证与 AI 记忆
    # ==========================================
    async def insert_account_history(self, history_data: Dict[str, Any]) -> bool:
        sql = """
            INSERT INTO account_history 
            (account_id, timestamp, total_assets, cash, buying_power, positions_val)
            VALUES (?, ?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(sql, (
                    history_data.get('account_id'), history_data.get('timestamp'), history_data.get('total_assets', 0.0),
                    history_data.get('cash', 0.0), history_data.get('buying_power', 0.0), history_data.get('positions_val', 0.0)
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            return False
        except Exception as e:
            logger.error(f"❌ 写入账户时序快照失败: {e}")
            return False

    async def insert_trade_ledger(self, trade_data: Dict[str, Any]) -> bool:
        sql = """
            INSERT OR IGNORE INTO trade_ledger 
            (order_id, account_id, symbol, action, price, qty, commission, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(sql, (
                    trade_data.get('order_id'), trade_data.get('account_id'), trade_data.get('symbol'),
                    trade_data.get('action'), trade_data.get('price', 0.0), trade_data.get('qty', 0),
                    trade_data.get('commission', 0.0), trade_data.get('timestamp')
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            return False
        except Exception as e:
            logger.error(f"❌ 写入交易流水失败: {e}")
            return False

    async def insert_ai_memory(self, memory_data: Dict[str, Any]) -> bool:
        sql = """
            INSERT OR IGNORE INTO ai_decision_memory 
            (event_id, symbol, action, confidence, original_reasoning, features_json, lesson_extracted, lesson_embedding, pnl_percentage)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        try:
            features = memory_data.get('features', {})
            features_json = json.dumps(features, ensure_ascii=False) if isinstance(features, dict) else str(features)
            
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(sql, (
                    memory_data.get('event_id'), memory_data.get('symbol'), memory_data.get('action'),
                    memory_data.get('confidence', 0.0), memory_data.get('reasoning', ''), features_json, 
                    memory_data.get('lesson_extracted', ''), memory_data.get('lesson_embedding', ''), memory_data.get('pnl_percentage', 0.0)
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            return False
        except Exception as e:
            logger.error(f"❌ 写入 AI 决策记忆失败: {e}")
            return False

    async def update_ai_memory_execution(self, event_id: str, account_id: str, order_id: str) -> bool:
        sql = """
            UPDATE ai_decision_memory 
            SET executed_account_id = ?, executed_order_id = ?
            WHERE event_id = ?
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(sql, (account_id, order_id, event_id))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            return False
        except Exception as e:
            logger.error(f"❌ 更新 AI 执行回环失败: {e}")
            return False
        
    # ==========================================
    # 📰 市场新闻入库 (Market News)
    # ==========================================
    async def insert_market_news(self, news_data: Dict[str, Any]) -> bool:
        sql = """
            INSERT OR IGNORE INTO market_news 
            (symbol, title, content, translated_title, translated_content, source, published_ts)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(sql, (
                    news_data.get('symbol'), news_data.get('title'), news_data.get('content', ''),
                    news_data.get('translated_title', ''), news_data.get('translated_content', ''),
                    news_data.get('source', 'Unknown'), news_data.get('published_ts', 0.0)
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            return False
        except Exception as e:
            logger.error(f"❌ 写入市场新闻失败: {e}")
            return False
        
    async def insert_system_telemetry(self, data: Dict[str, Any]) -> bool:
        sql = """
            INSERT INTO system_telemetry 
            (timestamp, cpu_usage, ram_usage, api_latency, event_queue_size)
            VALUES (?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(sql, (
                    data.get('timestamp', 0.0), data.get('cpu_usage', 0.0), data.get('ram_usage', 0.0),
                    data.get('api_latency', 0.0), data.get('event_queue_size', 0)
                ))
                await db.commit()
            return True
        except Exception:
            # 遥测是极高频容错数据，失败直接忽略，防止污染日志
            return False

            
    # ==========================================
    # 🔍 Read (查询方法)
    # ==========================================
    async def get_account_positions(self, account_id: str) -> List[Dict[str, Any]]:
        sql = "SELECT symbol, qty, can_sell_qty, avg_cost, market_val FROM account_positions WHERE account_id = ?"
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(sql, (account_id,)) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                return []
            logger.error(f"❌ 读取持仓快照失败: {e}")
            return []
        except Exception as e:
            logger.error(f"❌ 读取持仓快照异常: {e}")
            return []
        
    async def fetch_all(self, query: str, parameters: tuple = ()) -> List[Dict[str, Any]]:
        """
        提供给通用分析组件 (如 PerformanceTracker, Dashboard) 的只读聚合查询接口。
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(query, parameters) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                return []
            logger.error(f"❌ 通用查询执行失败 [{query}]: {e}")
            return []
        except Exception as e:
            logger.error(f"❌ 通用查询异常 [{query}]: {e}")
            return []