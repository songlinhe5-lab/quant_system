import logging
import aiosqlite
import sqlite3
import os
import json
from typing import Dict, List, Any, Optional

logger = logging.getLogger("DatabaseManager")

class DatabaseManager:
    """
    量化系统全局数据库管家 (v6.5 融券多空对冲版)
    采用 DAO 模式，包含自动建表 (自举) 能力、所有 CRUD 操作、防并发锁死(WAL)与基因级自愈。
    实现账户与资金的分离，并扩容了现金流水与风控额度体系。
    """
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    # ==========================================
    # 🏗️ 数据库初始化自举 (Self-Bootstrap & Migration)
    # ==========================================
    async def init_tables(self):
        """初始化数据库表结构，包含 V5 到 V6.5 的热迁移保护逻辑"""
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 开启 WAL 模式，极大降低并发锁死概率
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                
                # --- 🌟 物理类型热迁移修复 (解决 INTEGER 截断与旧版结构兼容) ---
                await self._perform_hot_migration(db)

                # ==================================================
                # 🏦 1. 账户与资金域 (Account & Funds)
                # ==================================================
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS broker_accounts (
                        acc_id TEXT PRIMARY KEY,
                        trd_env TEXT NOT NULL,
                        acc_type TEXT,
                        uni_card_num TEXT,
                        security_firm TEXT,
                        acc_status TEXT,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                await db.execute("""
                    CREATE TABLE IF NOT EXISTS account_funds (
                        acc_id TEXT PRIMARY KEY,
                        currency TEXT NOT NULL,
                        total_assets REAL DEFAULT 0.0,
                        securities_assets REAL DEFAULT 0.0,
                        cash REAL DEFAULT 0.0,
                        power REAL DEFAULT 0.0,
                        net_cash_power REAL DEFAULT 0.0,
                        frozen_cash REAL DEFAULT 0.0,
                        market_val REAL DEFAULT 0.0,
                        unrealized_pl REAL DEFAULT 0.0,
                        realized_pl REAL DEFAULT 0.0,
                        risk_level TEXT,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (acc_id) REFERENCES broker_accounts(acc_id) ON DELETE CASCADE
                    )
                """)

                await db.execute("""
                    CREATE TABLE IF NOT EXISTS account_cash_flow (
                        cashflow_id TEXT PRIMARY KEY,    
                        acc_id TEXT NOT NULL,
                        clearing_date TEXT NOT NULL,
                        settlement_date TEXT,
                        currency TEXT NOT NULL,
                        cashflow_type TEXT,
                        cashflow_direction TEXT,
                        cashflow_amount REAL NOT NULL,
                        cashflow_remark TEXT,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (acc_id) REFERENCES broker_accounts(acc_id) ON DELETE CASCADE
                    )
                """)
                try: await db.execute("CREATE INDEX IF NOT EXISTS idx_cashflow_date ON account_cash_flow(acc_id, clearing_date)")
                except Exception: pass

                # ==================================================
                # 🛡️ 2. 持仓与风控域 (Positions & Risk)
                # ==================================================
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS account_positions (
                        position_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        acc_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        stock_name TEXT,
                        position_side TEXT,
                        qty REAL NOT NULL,
                        can_sell_qty REAL NOT NULL,
                        cost_price REAL NOT NULL,
                        market_val REAL DEFAULT 0.0,
                        pl_val REAL DEFAULT 0.0,
                        pl_ratio REAL DEFAULT 0.0,
                        today_pl_val REAL DEFAULT 0.0,
                        unrealized_pl REAL DEFAULT 0.0,
                        realized_pl REAL DEFAULT 0.0,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(acc_id, symbol, position_side),
                        FOREIGN KEY (acc_id) REFERENCES broker_accounts(acc_id) ON DELETE CASCADE
                    )
                """)

                await db.execute("""
                    CREATE TABLE IF NOT EXISTS account_trading_limits (
                        acc_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        price_ref REAL NOT NULL,
                        max_cash_buy REAL DEFAULT 0.0,
                        max_margin_buy REAL DEFAULT 0.0,
                        max_position_sell REAL DEFAULT 0.0,
                        max_sell_short REAL DEFAULT 0.0,
                        long_required_im REAL DEFAULT 0.0,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (acc_id, symbol),
                        FOREIGN KEY (acc_id) REFERENCES broker_accounts(acc_id) ON DELETE CASCADE
                    )
                """)

                # ==================================================
                # 📊 3. 全局标的融资融券状态表 (Stock Margin)
                # ==================================================
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS stock_margin_rates (
                        symbol TEXT PRIMARY KEY,
                        is_long_permit BOOLEAN,
                        is_short_permit BOOLEAN,
                        short_pool_remain REAL DEFAULT 0.0,
                        short_fee_rate REAL DEFAULT 0.0,
                        im_long_ratio REAL DEFAULT 1.0,
                        im_short_ratio REAL DEFAULT 1.0,
                        mm_long_ratio REAL DEFAULT 1.0,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # ==================================================
                # 🌊 4. 其它核心 Stream 历史与追踪表 (保持兼容)
                # ==================================================
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS account_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        account_id TEXT NOT NULL,
                        timestamp REAL NOT NULL,
                        total_assets REAL NOT NULL,
                        cash REAL NOT NULL,
                        buying_power REAL NOT NULL,
                        positions_val REAL NOT NULL,
                        FOREIGN KEY (account_id) REFERENCES broker_accounts(acc_id) ON DELETE CASCADE
                    )
                """)

                # 🌟 核心修复点 1：将 trade_ledger 表的 qty 字段从 INTEGER 变更为 REAL
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS trade_ledger (
                        order_id TEXT PRIMARY KEY,
                        account_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        action TEXT NOT NULL,
                        price REAL NOT NULL,
                        qty REAL NOT NULL,
                        commission REAL DEFAULT 0.0,
                        timestamp REAL NOT NULL,
                        FOREIGN KEY (account_id) REFERENCES broker_accounts(acc_id)
                    )
                """)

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
                        FOREIGN KEY (executed_account_id) REFERENCES broker_accounts(acc_id),
                        FOREIGN KEY (executed_order_id) REFERENCES trade_ledger(order_id)
                    )
                """)
                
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
                
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS system_telemetry (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp REAL NOT NULL,
                        cpu_usage REAL NOT NULL,
                        ram_usage REAL NOT NULL,
                        net_latency_ms REAL NOT NULL,
                        proc_latency_ms REAL NOT NULL,
                        queue_size INTEGER NOT NULL,
                        disk_usage REAL,       
                        active_tasks INTEGER,  
                        uptime_sec REAL,       
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # ==================================================
                # 🤖 5. AI 算力与 Token 精确审计表 (新增)
                # ==================================================
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS ai_token_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp REAL NOT NULL,
                        source_plugin TEXT NOT NULL,
                        model_name TEXT NOT NULL,
                        prompt_tokens INTEGER DEFAULT 0,
                        completion_tokens INTEGER DEFAULT 0,
                        total_tokens INTEGER DEFAULT 0,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # ==================================================
                # 🎯 5. 量化盘前筛选与打分 (Screener Pipeline) -> 核心补充
                # ==================================================
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS daily_screener_results (
                        date TEXT NOT NULL,
                        Rank INTEGER NOT NULL,
                        Ticker TEXT NOT NULL,
                        Total_Score REAL NOT NULL,
                        PRIMARY KEY (date, Ticker)
                    )
                """)
                await db.execute("CREATE INDEX IF NOT EXISTS idx_screener_date ON daily_screener_results(date)")

                await db.commit()
                logger.debug("✅ 数据库 V6.5 核心表结构核对/初始化完成！")
        except Exception as e:
            logger.error(f"❌ 数据库初始化异常: {e}", exc_info=True)
            
    async def execute_write(self, query: str, params: tuple = ()) -> bool:
        """
        底层物理写入封装，统一处理连接与事务提交
        """
        import aiosqlite
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                await db.execute(query, params)
                await db.commit()
            return True
        except Exception as e:
            if hasattr(self, 'logger'):
                logger.error(f"❌ 数据库写入执行失败: {e}")
            else:
                import logging
                logging.getLogger("DatabaseManager").error(f"❌ 数据库写入执行失败: {e}")
            return False
        
    async def _perform_hot_migration(self, db: aiosqlite.Connection):
        """🌟 核心增强：探测并修复 trade_ledger 物理精度字段"""
        try:
            # 1. 检查 trade_ledger.qty 是否为旧版 INTEGER
            async with db.execute("PRAGMA table_info(trade_ledger)") as cursor:
                columns = await cursor.fetchall()
                if not columns: return
                
                needs_migration = False
                for col in columns:
                    if col[1] == 'qty' and 'INT' in str(col[2]).upper():
                        needs_migration = True
                        break
                
                if needs_migration:
                    logger.warning("🚨 监测到 trade_ledger.qty 物理字段为旧版 INTEGER，正在执行数据平移升级...")
                    
                    # 采用“备份-重建-还原”三步走策略
                    await db.execute("ALTER TABLE trade_ledger RENAME TO old_trade_ledger")
                    
                    # 重新按 REAL 标准建表
                    await db.execute("""
                        CREATE TABLE trade_ledger (
                            order_id TEXT PRIMARY KEY,
                            account_id TEXT NOT NULL,
                            symbol TEXT NOT NULL,
                            action TEXT NOT NULL,
                            price REAL NOT NULL,
                            qty REAL NOT NULL,
                            commission REAL DEFAULT 0.0,
                            timestamp REAL NOT NULL
                        )
                    """)
                    
                    # 数据平移 (显式指定字段，防止未来增删列导致失效)
                    await db.execute("""
                        INSERT INTO trade_ledger (order_id, account_id, symbol, action, price, qty, commission, timestamp)
                        SELECT order_id, account_id, symbol, action, price, CAST(qty AS REAL), commission, timestamp 
                        FROM old_trade_ledger
                    """)
                    
                    await db.execute("DROP TABLE old_trade_ledger")
                    logger.info("✅ trade_ledger 物理字段已成功升级为 REAL 类型，数据已完整对齐。")

            # 🌟 修复 1：为旧表追加 28 日新增的 3 个遥测字段，防止 INSERT 抛出列数不匹配错误被静默吞噬
            for col_def in ["disk_usage REAL DEFAULT 0.0", "active_tasks INTEGER DEFAULT 0", "uptime_sec REAL DEFAULT 0.0"]:
                try:
                    await db.execute(f"ALTER TABLE system_telemetry ADD COLUMN {col_def}")
                except Exception:
                    pass # 如果字段已存在，会安全跳过
        except sqlite3.OperationalError as e:
            # 捕捉表不存在的情况，跳过迁移，让后续的 CREATE TABLE 去处理
            if "no such table" in str(e).lower(): pass
        except Exception as e:
            logger.error(f"⚠️ 热迁移脚本执行异常 (已跳过): {e}")

    # ==========================================
    # 🏦 Domain 1: 账户与资金写方法
    # ==========================================
    async def upsert_broker_account(self, acc_data: Dict[str, Any]) -> bool:
        """
        向后兼容层：接收原有的复合字典，智能将其拆分路由入 META 表和 FUNDS 表。
        """
        acc_id = str(acc_data.get('account_id') or acc_data.get('acc_id', ''))
        if not acc_id: 
            return False

        sql_meta = """
            INSERT INTO broker_accounts (acc_id, trd_env, acc_type, security_firm, acc_status)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(acc_id) DO UPDATE SET
            trd_env=excluded.trd_env, acc_type=excluded.acc_type, security_firm=excluded.security_firm, acc_status=excluded.acc_status
        """
        sql_fund = """
            INSERT INTO account_funds (acc_id, currency, total_assets, securities_assets, cash, power, net_cash_power, frozen_cash, market_val, unrealized_pl, realized_pl, risk_level, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(acc_id) DO UPDATE SET
            currency=excluded.currency, total_assets=excluded.total_assets, securities_assets=excluded.securities_assets, cash=excluded.cash, power=excluded.power, net_cash_power=excluded.net_cash_power, frozen_cash=excluded.frozen_cash, market_val=excluded.market_val, unrealized_pl=excluded.unrealized_pl, realized_pl=excluded.realized_pl, risk_level=excluded.risk_level, updated_at=CURRENT_TIMESTAMP
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                
                # 写入账户元数据
                await db.execute(sql_meta, (
                    acc_id, 
                    str(acc_data.get('env') or acc_data.get('trd_env', 'REAL')),
                    str(acc_data.get('acc_type', 'MARGIN')),
                    str(acc_data.get('security_firm') or acc_data.get('broker_name', 'FUTU')),
                    str(acc_data.get('acc_status', 'NORMAL'))
                ))
                
                # 写入高频资金快照
                await db.execute(sql_fund, (
                    acc_id,
                    str(acc_data.get('currency', 'USD')),
                    float(acc_data.get('total_assets', 0.0)),
                    float(acc_data.get('securities_assets', 0.0)),
                    float(acc_data.get('cash', 0.0)),
                    float(acc_data.get('power') or acc_data.get('buying_power', 0.0)),
                    float(acc_data.get('net_cash_power', 0.0)),
                    float(acc_data.get('frozen_cash', 0.0)),
                    float(acc_data.get('market_val') or acc_data.get('positions_val', 0.0)),
                    float(acc_data.get('unrealized_pl', 0.0)),
                    float(acc_data.get('realized_pl', 0.0)),
                    str(acc_data.get('risk_level', 'SAFE'))
                ))
                
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库底层物理锁/语法拒绝 [upsert_broker_account]: {e}", exc_info=True)
            return False
        except Exception as e:
            logger.error(f"❌ 写入资金账户状态逻辑崩溃: {e}", exc_info=True)
            return False

    async def insert_account_cash_flow(self, cashflows: List[Dict[str, Any]]) -> bool:
        """新增：写入账户现金流水表"""
        if not cashflows: return True
        sql = """
            INSERT OR IGNORE INTO account_cash_flow 
            (cashflow_id, acc_id, clearing_date, settlement_date, currency, cashflow_type, cashflow_direction, cashflow_amount, cashflow_remark)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                
                values = [
                    (str(c.get('cashflow_id')), str(c.get('acc_id')), str(c.get('clearing_date')), 
                     str(c.get('settlement_date')), str(c.get('currency', 'USD')), str(c.get('cashflow_type', '')),
                     str(c.get('cashflow_direction', '')), float(c.get('cashflow_amount', 0.0)), str(c.get('cashflow_remark', '')))
                    for c in cashflows
                ]
                await db.executemany(sql, values)
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [insert_account_cash_flow]: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ 写入现金流水失败: {e}")
            return False

    # ==========================================
    # 🛡️ Domain 2: 持仓与风控限额写方法
    # ==========================================
    async def upsert_account_positions(self, account_id: str, positions: List[Dict[str, Any]]) -> bool:
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute("DELETE FROM account_positions WHERE acc_id = ?", (account_id,))
                
                if positions:
                    sql = """
                        INSERT INTO account_positions 
                        (acc_id, symbol, stock_name, position_side, qty, can_sell_qty, cost_price, market_val, pl_val, pl_ratio, today_pl_val, unrealized_pl, realized_pl, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """
                    values = []
                    for p in positions:
                        # 1. 提取原始异构数据并强制转为浮点数 float
                        raw_qty = float(p.get('qty', 0.0))
                        raw_can_sell = float(p.get('can_sell_qty', 0.0))
                        raw_market_val = float(p.get('market_val', 0.0))
                        
                        # 2. 核心防线：严格通过数值符号或传入标识判定方向
                        side = str(p.get('position_side', 'LONG' if raw_qty >= 0 else 'SHORT')).upper()
                        
                        # 3. 数据层归一化（Normalization）：统一切换为绝对值浮点数，消灭脏号撕裂
                        abs_qty = abs(raw_qty)
                        abs_can_sell_qty = abs(raw_can_sell)
                        abs_market_val = abs(raw_market_val)
                        
                        values.append((
                            account_id, 
                            str(p.get('symbol', '')), 
                            str(p.get('stock_name', '')), 
                            side,
                            abs_qty,           # 📌 修正：Float 且绝对值化
                            abs_can_sell_qty,  # 📌 修正：Float 且绝对值化
                            float(p.get('cost_price') or p.get('avg_cost', 0.0)), 
                            abs_market_val,    # 📌 修正：空头市值取绝对值，避免 UI 渲染负资产
                            float(p.get('pl_val', 0.0)), 
                            float(p.get('pl_ratio', 0.0)),
                            float(p.get('today_pl_val', 0.0)),
                            float(p.get('unrealized_pl', 0.0)),
                            float(p.get('realized_pl', 0.0))
                        ))
                    await db.executemany(sql, values)
                
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库底层物理锁/语法拒绝 [upsert_account_positions]: {e}", exc_info=True)
            return False
        except Exception as e:
            logger.error(f"❌ 批量写入持仓快照逻辑崩溃: {e}", exc_info=True)
            return False

    async def upsert_trading_limits(self, acc_id: str, limits: List[Dict[str, Any]]) -> bool:
        """新增：写入个股极限购买力测算，供发单前实时扣减"""
        if not limits: return True
        sql = """
            INSERT INTO account_trading_limits 
            (acc_id, symbol, price_ref, max_cash_buy, max_margin_buy, max_position_sell, max_sell_short, long_required_im, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(acc_id, symbol) DO UPDATE SET
            price_ref=excluded.price_ref, max_cash_buy=excluded.max_cash_buy, max_margin_buy=excluded.max_margin_buy,
            max_position_sell=excluded.max_position_sell, max_sell_short=excluded.max_sell_short, 
            long_required_im=excluded.long_required_im, updated_at=CURRENT_TIMESTAMP
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                values = [
                    (acc_id, str(l.get('symbol')), float(l.get('price_ref', 0.0)), float(l.get('max_cash_buy', 0.0)),
                     float(l.get('max_margin_buy', 0.0)), float(l.get('max_position_sell', 0.0)), 
                     float(l.get('max_sell_short', 0.0)), float(l.get('long_required_im', 0.0)))
                    for l in limits
                ]
                await db.executemany(sql, values)
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [upsert_trading_limits]: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ 写入最大交易额度快照失败: {e}")
            return False

    # ==========================================
    # 📊 Domain 3: 标的融资数据域
    # ==========================================
    async def upsert_stock_margin_rates(self, rates: List[Dict[str, Any]]) -> bool:
        """新增：写入标的全局融券费率及做空余量"""
        if not rates: return True
        sql = """
            INSERT INTO stock_margin_rates 
            (symbol, is_long_permit, is_short_permit, short_pool_remain, short_fee_rate, im_long_ratio, im_short_ratio, mm_long_ratio, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(symbol) DO UPDATE SET
            is_long_permit=excluded.is_long_permit, is_short_permit=excluded.is_short_permit, 
            short_pool_remain=excluded.short_pool_remain, short_fee_rate=excluded.short_fee_rate,
            im_long_ratio=excluded.im_long_ratio, im_short_ratio=excluded.im_short_ratio, 
            mm_long_ratio=excluded.mm_long_ratio, updated_at=CURRENT_TIMESTAMP
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                values = [
                    (str(r.get('symbol')), bool(r.get('is_long_permit', True)), bool(r.get('is_short_permit', False)),
                     float(r.get('short_pool_remain', 0.0)), float(r.get('short_fee_rate', 0.0)),
                     float(r.get('im_long_ratio', 1.0)), float(r.get('im_short_ratio', 1.0)), float(r.get('mm_long_ratio', 1.0)))
                    for r in rates
                ]
                await db.executemany(sql, values)
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [upsert_stock_margin_rates]: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ 写入融资融券基准池数据失败: {e}")
            return False

    # ==========================================
    # 🌊 Domain 4: 其他 Stream 流表 (历史与流水)
    # ==========================================
    async def insert_account_history(self, history_data: Dict[str, Any]) -> bool:
        sql = """
            INSERT INTO account_history 
            (account_id, timestamp, total_assets, cash, buying_power, positions_val)
            VALUES (?, ?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (
                    str(history_data.get('account_id') or history_data.get('acc_id')), 
                    history_data.get('timestamp'), float(history_data.get('total_assets', 0.0)),
                    float(history_data.get('cash', 0.0)), float(history_data.get('buying_power', 0.0)), 
                    float(history_data.get('positions_val', 0.0))
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [insert_account_history]: {e}")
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
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (
                    str(trade_data.get('order_id')), str(trade_data.get('account_id') or trade_data.get('acc_id')), 
                    str(trade_data.get('symbol')), str(trade_data.get('action')), 
                    # 🌟 核心修复点 2：彻底弃用 int() 强转，改用 float() 以支持加密资产的精确小数交割
                    float(trade_data.get('price', 0.0)), float(trade_data.get('qty', 0.0)),
                    float(trade_data.get('commission', 0.0)), float(trade_data.get('timestamp') or 0.0)
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [insert_trade_ledger]: {e}")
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
            
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (
                    str(memory_data.get('event_id')), str(memory_data.get('symbol')), str(memory_data.get('action')),
                    float(memory_data.get('confidence', 0.0)), 
                    str(memory_data.get('original_reasoning', '')), 
                    features_json, 
                    str(memory_data.get('lesson_extracted', '')), str(memory_data.get('lesson_embedding', '')), 
                    float(memory_data.get('pnl_percentage', 0.0))
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [insert_ai_memory]: {e}")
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
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (str(account_id), str(order_id), str(event_id)))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [update_ai_memory_execution]: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ 更新 AI 执行回环失败: {e}")
            return False
        
    
    # 🌟 新增：支持直接通过 order_id 回写盈亏比
    async def update_decision_pnl(self, executed_order_id: str, pnl_pct: float) -> bool:
        sql = """
            UPDATE ai_decision_memory 
            SET pnl_percentage = ? 
            WHERE executed_order_id = ?
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (pnl_pct, executed_order_id))
                await db.commit()
            return True
        except Exception as e:
            logger.error(f"❌ 物理回写真实盈亏失败: {e}")
            return False
        
    async def update_ai_memory_lesson(self, order_id: str, lesson: str) -> bool:
        """
        🧠 [RAG 专用] 将大模型反思提取出的教训 (Lesson) 刻录回海马体
        """
        query = "UPDATE ai_decision_memory SET lesson_extracted = ? WHERE executed_order_id = ?"
        try:
            return await self.execute_write(query, (lesson, order_id))
        except Exception as e:
            logger.error(f"❌ 刻录 RAG 教训失败: {e}")
            return False
        
    async def insert_market_news(self, news_data: Dict[str, Any]) -> bool:
        sql = """
            INSERT OR IGNORE INTO market_news 
            (symbol, title, content, translated_title, translated_content, source, published_ts)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (
                    str(news_data.get('symbol')), str(news_data.get('title')), str(news_data.get('content', '')),
                    str(news_data.get('translated_title', '')), str(news_data.get('translated_content', '')),
                    str(news_data.get('source', 'Unknown')), float(news_data.get('published_ts', 0.0))
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [insert_market_news]: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ 写入市场新闻失败: {e}")
            return False
        
    async def insert_system_telemetry(self, data: Dict[str, Any]) -> bool:
        sql = """
            INSERT INTO system_telemetry 
            (timestamp, cpu_usage, ram_usage, net_latency_ms, proc_latency_ms, queue_size, disk_usage, active_tasks, uptime_sec)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (
                    float(data.get('timestamp', 0.0)), float(data.get('cpu_usage', 0.0)), 
                    float(data.get('ram_usage', 0.0)),
                    float(data.get('net_latency_ms', 0.0)), 
                    float(data.get('proc_latency_ms', 0.0)),
                    int(data.get('queue_size', 0)),
                    float(data.get('disk_usage', 0.0)),     # 🌟 写入磁盘率
                    int(data.get('active_tasks', 0)),       # 🌟 写入协程数
                    float(data.get('uptime_sec', 0.0))      # 🌟 写入运行时长
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                # 兼容自举逻辑
                import asyncio
                asyncio.create_task(self.init_tables())
            else:
                logger.error(f"❌ 遥测数据落盘触发物理锁/语法错误: {e}", exc_info=True)
            return False
        except Exception as e:
            # 🌟 必须打印出来！不能裸用 return False
            logger.error(f"❌ 遥测数据写入彻底失败: {e}", exc_info=True)
            return False
        
    async def insert_ai_token_usage(self, data: Dict[str, Any]) -> bool:
        """🌟 新增：物理落盘真实 Token 消耗"""
        sql = """
            INSERT INTO ai_token_ledger 
            (timestamp, source_plugin, model_name, prompt_tokens, completion_tokens, total_tokens)
            VALUES (?, ?, ?, ?, ?, ?)
        """
        try:
            # 🌟 核心修复：增加 timeout=15.0，让瞬间爆发的高并发 Token 写入请求自动排队，防止 SQLite 写锁崩溃！
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute(sql, (
                    float(data.get('timestamp', 0.0)), str(data.get('source_plugin', '')),
                    str(data.get('model_name', '')), int(data.get('prompt_tokens', 0)),
                    int(data.get('completion_tokens', 0)), int(data.get('total_tokens', 0))
                ))
                await db.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                await self.init_tables()
            else:
                logger.error(f"❌ 数据库操作拒绝 [insert_ai_token_usage]: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ 写入 AI Token 账本失败: {e}")
            return False
        
    # ==========================================
    # 🌟 遥测数据物理瘦身与提速防线
    # ==========================================
    async def prune_telemetry_data(self, keep_days: int = 1) -> None:
        """
        [物理瘦身] 清理历史遥测数据，防止数据库膨胀导致 UI 渲染卡死。
        默认只保留最近 24 小时的监控数据。
        """
        import time
        cutoff_ts = time.time() - (keep_days * 86400)
        
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 1. 建立时间戳索引 (极大加速前端的倒序查询，将全表扫描变为毫秒级索引查找)
                await db.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_ts ON system_telemetry(timestamp)")
                
                # 2. 删除过期的遥测垃圾数据
                cursor = await db.execute("DELETE FROM system_telemetry WHERE timestamp < ?", (cutoff_ts,))
                deleted_rows = cursor.rowcount
                await db.commit()
                
                # 3. 如果删除了大量数据，执行 VACUUM 强制释放 SQLite 底层的物理磁盘空间
                if deleted_rows > 1000:
                    await db.execute("VACUUM")
                    logger.info(f"🧹 [数据库瘦身] 成功清理 {deleted_rows} 条过期遥测数据，已释放物理磁盘空间！")
                    
        except Exception as e:
            logger.error(f"❌ 遥测数据瘦身失败: {e}")
            
    async def get_recent_telemetry(self, limit: int = 200) -> list:
        """
        [前端极速查询] 强制限制查询条数，杜绝全表扫描。
        供你的 API 接口调用，保证大屏秒开。
        """
        sql = "SELECT * FROM system_telemetry ORDER BY timestamp DESC LIMIT ?"
        try:
            async with aiosqlite.connect(self.db_path, timeout=5.0) as db:
                # 设置返回字典格式
                db.row_factory = aiosqlite.Row
                async with db.execute(sql, (limit,)) as cursor:
                    rows = await cursor.fetchall()
                    # 将倒序查出的最新数据反转回正序，供前端 Echarts 正常从左向右渲染
                    # 🌟 修复：使用 list(rows)[::-1]，确保切片操作安全
                    rows_list = list(rows)
                    return [dict(row) for row in rows_list[::-1]]
        except Exception as e:
            logger.error(f"❌ 读取遥测数据失败: {e}")
            return []

    # ==========================================
    # 🔍 通用 Read (聚合与检索查询)
    # ==========================================
    async def get_account_positions(self, account_id: str) -> List[Dict[str, Any]]:
        sql = "SELECT symbol, qty, can_sell_qty, cost_price as avg_cost, market_val FROM account_positions WHERE acc_id = ?"
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                db.row_factory = aiosqlite.Row
                async with db.execute(sql, (str(account_id),)) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                return []
            logger.error(f"❌ 数据库操作拒绝 [get_account_positions]: {e}")
            return []
        except Exception as e:
            logger.error(f"❌ 读取持仓快照异常: {e}")
            return []
        
    async def fetch_rag_lessons(self, symbol: str, limit: int = 3) -> list:
        """
        🧠 [RAG 专用] 提取特定标的的历史教训 (Lessons)
        优先提取产生亏损 (pnl_percentage < 0) 的深度批判，用于防止 AI 重蹈覆辙。
        """
        query = """
            SELECT action, pnl_percentage, lesson_extracted
            FROM ai_decision_memory
            WHERE symbol = ? 
              AND lesson_extracted IS NOT NULL 
              AND lesson_extracted != ''
            ORDER BY 
              CASE WHEN pnl_percentage < 0 THEN 0 ELSE 1 END, -- 亏损的教训排在最前面
              created_at DESC
            LIMIT ?
        """
        try:
            return await self.fetch_all(query, (symbol, limit))
        except Exception as e:
            # 兼容日志输出
            import logging
            logging.getLogger("DatabaseManager").error(f"❌ RAG 经验检索失败: {e}")
            return []
        
    async def fetch_decision_by_order_id(self, order_id: str) -> Optional[dict]:
        """
        🧠 [RAG 专用] 根据物理成交单号，追溯提取当初 AI 的完整思考记忆
        """
        query = "SELECT * FROM ai_decision_memory WHERE executed_order_id = ?"
        try:
            res = await self.fetch_all(query, (order_id,))
            return res[0] if res else None
        except Exception as e:
            logger.error(f"❌ 提取 AI 决策记忆失败: {e}")
            return None
        
    # ==========================================
    # 🔍 新增: Screener 筛选池读写方法 (Dao 层)
    # ==========================================
    async def fetch_today_screened_targets(self, date_str: str, top_n: int, market: Optional[str] = None) -> List[str]:
        """
        按日期和市场提取排行榜 Top 目标
        利用 SQL LIKE 语句精准隔离不同市场的 Ticker，防止 Rank 排序串台。
        如果 market 未指定，则分别获取每个市场 (HK和US) 的 Top N 并合并返回。
        """
        try:
            # 定义各个市场的专用隔离查询语句
            hk_query = "SELECT Ticker FROM daily_screener_results WHERE date = ? AND Ticker LIKE '%.HK' ORDER BY Rank ASC LIMIT ?"
            us_query = "SELECT Ticker FROM daily_screener_results WHERE date = ? AND Ticker NOT LIKE '%.HK' ORDER BY Rank ASC LIMIT ?"
            
            combined_targets = []
            
            # 【架构级优化】利用条件穿透，避免深层 if-else，同时处理独立市场请求或全市场请求
            if market == "HK" or market is None:
                res_hk = await self.fetch_all(hk_query, (date_str, top_n))
                if res_hk: 
                    combined_targets.extend([row['Ticker'] for row in res_hk])
                    
            if market == "US" or market is None:
                res_us = await self.fetch_all(us_query, (date_str, top_n))
                if res_us: 
                    combined_targets.extend([row['Ticker'] for row in res_us])
                    
            return combined_targets
            
        except Exception as e:
            logger.error(f"❌ 检索盘前筛选池异常: {e}")
            return []
        
    async def fetch_all(self, query: str, parameters: tuple = ()) -> List[Dict[str, Any]]:
        """
        提供给通用分析组件 (如 Dashboard, PerformanceTracker) 的只读聚合查询接口。
        """
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                # 🌟 核心优化：每次连接时显式宣告以 WAL 模式运行，极大缓解锁冲突
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                db.row_factory = aiosqlite.Row
                async with db.execute(query, parameters) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                return []
            logger.error(f"❌ 数据库操作拒绝 [fetch_all - {query}]: {e}")
            return []
        except Exception as e:
            logger.error(f"❌ 通用查询异常 [{query}]: {e}")
            return []