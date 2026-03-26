import unittest
import os
import asyncio
import time
import json
import sqlite3
from pathlib import Path

import aiosqlite

# 假设您的代码存放在 src/core/database.py 中
from src.core.database import DatabaseManager

class TestDatabaseManager(unittest.IsolatedAsyncioTestCase):
    """
    🏦 量化系统全局数据库管家 (DatabaseManager v6.5) 单元测试
    """

    async def asyncSetUp(self):
        """测试准备：创建一个临时的独立数据库环境"""
        self.test_db_path = "data/test_quant_system.db"
        # 确保目录存在
        os.makedirs(os.path.dirname(self.test_db_path), exist_ok=True)
        
        # 实例化被测对象
        self.db = DatabaseManager(self.test_db_path)
        # 初始化表结构
        await self.db.init_tables()

    async def asyncTearDown(self):
        """测试清理：销毁临时数据库文件"""
        if os.path.exists(self.test_db_path):
            # 稍作等待确保连接释放
            await asyncio.sleep(0.1)
            try:
                os.remove(self.test_db_path)
                # 同时清理 WAL 产生的临时文件
                for ext in ["-wal", "-shm"]:
                    if os.path.exists(self.test_db_path + ext):
                        os.remove(self.test_db_path + ext)
            except Exception:
                pass

    # ==========================================
    # 🏦 1. 账户与资金域测试
    # ==========================================
    async def test_upsert_broker_account_and_funds(self):
        """测试场景：账户元数据与资金快照的原子写入与更新"""
        acc_data = {
            "account_id": "FUTU_TEST_001",
            "env": "REAL",
            "acc_type": "MARGIN",
            "currency": "USD",
            "total_assets": 100000.0,
            "cash": 50000.0,
            "buying_power": 200000.0,
            "positions_val": 50000.0
        }
        
        # 1. 首次写入
        success = await self.db.upsert_broker_account(acc_data)
        self.assertTrue(success)
        
        # 2. 验证数据一致性
        res = await self.db.fetch_all("SELECT * FROM account_funds WHERE acc_id = ?", ("FUTU_TEST_001",))
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["total_assets"], 100000.0)
        self.assertEqual(res[0]["power"], 200000.0)
        
        # 3. 覆盖更新
        acc_data["total_assets"] = 110000.0
        await self.db.upsert_broker_account(acc_data)
        res_update = await self.db.fetch_all("SELECT total_assets FROM account_funds WHERE acc_id = ?", ("FUTU_TEST_001",))
        self.assertEqual(res_update[0]["total_assets"], 110000.0)

    async def test_insert_cash_flow(self):
        """测试场景：现金流水表批量写入"""
        flows = [
            {
                "cashflow_id": "CF_001", "acc_id": "ACC_1", "clearing_date": "2026-03-19",
                "currency": "HKD", "cashflow_amount": 500.0, "cashflow_remark": "Dividend"
            },
            {
                "cashflow_id": "CF_002", "acc_id": "ACC_1", "clearing_date": "2026-03-19",
                "currency": "HKD", "cashflow_amount": -10.0, "cashflow_remark": "Fee"
            }
        ]
        # 先注入账户以满足外键（如果业务逻辑未强制关联，则可直接写）
        await self.db.upsert_broker_account({"account_id": "ACC_1", "env": "SIM"})
        
        success = await self.db.insert_account_cash_flow(flows)
        self.assertTrue(success)
        
        res = await self.db.fetch_all("SELECT COUNT(*) as count FROM account_cash_flow")
        self.assertEqual(res[0]["count"], 2)

    # ==========================================
    # 🛡️ 2. 持仓与风控域测试
    # ==========================================
    async def test_upsert_positions_overwrite_logic(self):
        """测试场景：验证持仓快照的“先删后写”全覆盖逻辑"""
        acc_id = "POS_TEST_888"
        pos_list = [
            {"symbol": "US.AAPL", "qty": 100, "avg_cost": 150.0, "market_val": 18000.0},
            {"symbol": "US.NVDA", "qty": 50, "avg_cost": 800.0, "market_val": 45000.0}
        ]
        
        # 1. 初始同步
        await self.db.upsert_account_positions(acc_id, pos_list)
        current_pos = await self.db.get_account_positions(acc_id)
        self.assertEqual(len(current_pos), 2)
        
        # 2. 模拟清仓 AAPL，新增 TSLA
        new_pos_list = [
            {"symbol": "US.NVDA", "qty": 50, "avg_cost": 800.0, "market_val": 45000.0},
            {"symbol": "US.TSLA", "qty": 200, "avg_cost": 170.0, "market_val": 34000.0}
        ]
        await self.db.upsert_account_positions(acc_id, new_pos_list)
        
        updated_pos = await self.db.get_account_positions(acc_id)
        symbols = [p["symbol"] for p in updated_pos]
        self.assertIn("US.TSLA", symbols)
        self.assertNotIn("US.AAPL", symbols) # AAPL 应该被物理清除

    async def test_trading_limits_and_margin_rates(self):
        """测试场景：个股极限购买力与融券池状态"""
        # 1. 写入风控额度
        limits = [{
            "symbol": "US.TSLA", "price_ref": 170.0, 
            "max_cash_buy": 1000, "max_sell_short": 500
        }]
        await self.db.upsert_trading_limits("ACC_1", limits)
        
        # 2. 写入融券池数据
        rates = [{
            "symbol": "US.TSLA", "is_short_permit": True, 
            "short_pool_remain": 100000, "short_fee_rate": 0.02
        }]
        await self.db.upsert_stock_margin_rates(rates)
        
        # 3. 验证
        res = await self.db.fetch_all("SELECT short_pool_remain FROM stock_margin_rates WHERE symbol='US.TSLA'")
        self.assertEqual(res[0]["short_pool_remain"], 100000.0)

    # ==========================================
    # 🧠 3. AI 记忆与血缘追踪测试
    # ==========================================
    async def test_ai_memory_execution_loop(self):
        """测试场景：验证从 AI 决策到 订单成交 的完整血缘更新链路"""
        event_id = "EV_SIGNAL_001"
        order_id = "ORD_FUTU_999"
        
        # 1. 记录 AI 思路
        memory = {
            "event_id": event_id, "symbol": "US.AAPL", "action": "BUY",
            "confidence": 85.0, "original_reasoning": "RSI Oversold",
            "features": {"rsi": 25, "macd": "gold_cross"}
        }
        await self.db.insert_ai_memory(memory)
        
        # 2. 模拟订单成交，回填执行信息
        await self.db.update_ai_memory_execution(event_id, "REAL_ACC", order_id)
        
        # 3. 模拟结算引擎计算出 PnL 后回写
        await self.db.update_decision_pnl(order_id, 2.5) # 2.5% Profit
        
        # 4. 验证最终海马体记录
        final_memory = await self.db.fetch_all("SELECT * FROM ai_decision_memory WHERE event_id = ?", (event_id,))
        self.assertEqual(final_memory[0]["executed_order_id"], order_id)
        self.assertEqual(final_memory[0]["pnl_percentage"], 2.5)
        
        # 验证 JSON 解析
        features = json.loads(final_memory[0]["features_json"])
        self.assertEqual(features["rsi"], 25)

    # ==========================================
    # 🌊 4. 遥测、Token 与情报测试
    # ==========================================
    async def test_telemetry_and_token_audit(self):
        """测试场景：硬件监控指标与 Token 审计落盘"""
        # 1. 遥测数据
        telemetry = {"timestamp": time.time(), "cpu_usage": 15.5, "ram_usage": 40.0, "queue_size": 5}
        await self.db.insert_system_telemetry(telemetry)
        
        # 2. Token 消耗
        token_usage = {
            "timestamp": time.time(), "source_plugin": "CIO_Agent",
            "model_name": "gpt-4-turbo", "prompt_tokens": 1000, "total_tokens": 1200
        }
        await self.db.insert_ai_token_usage(token_usage)
        
        # 3. 验证
        res_token = await self.db.fetch_all("SELECT prompt_tokens FROM ai_token_ledger")
        self.assertEqual(res_token[0]["prompt_tokens"], 1000)

    async def test_market_news_unique_constraint(self):
        """测试场景：验证新闻排重机制 (Symbol + Title 唯一约束)"""
        news = {
            "symbol": "US.NVDA", "title": "Nvidia Earnings Surprise",
            "content": "Revenue beat expectation.", "source": "Bloomberg"
        }
        # 第一次插入
        await self.db.insert_market_news(news)
        # 第二次插入相同内容
        await self.db.insert_market_news(news)
        
        # 数据库中应只有一条
        res = await self.db.fetch_all("SELECT COUNT(*) as count FROM market_news WHERE symbol='US.NVDA'")
        self.assertEqual(res[0]["count"], 1)

    # ==========================================
    # 🛠️ 5. 系统韧性与自愈测试
    # ==========================================
    async def test_database_auto_bootstrap_on_error(self):
        """测试场景：模拟表丢失时，执行写操作是否能触发自动补齐建表"""
        # 1. 物理删除一个表
        async with aiosqlite.connect(self.test_db_path, timeout=15.0) as db:
            await db.execute("DROP TABLE broker_accounts")
            await db.commit()
            
        # 2. 尝试写入，upsert_broker_account 内部捕获异常并调用 init_tables
        acc_data = {"account_id": "RECOVER_TEST", "env": "SIM"}
        initial_success = await self.db.upsert_broker_account(acc_data)
        self.assertFalse(initial_success, "第一次写入应因为表不存在而返回 False，并触发自愈")
        
        # 3. 再次尝试写入 (第二次调用)
        # 此时 init_tables() 已经完成，表结构已补齐，写入应成功返回 True
        retry_success = await self.db.upsert_broker_account(acc_data)
        self.assertTrue(retry_success, "第二次写入应在自愈完成后成功")
        
        # 4. 验证物理存盘结果
        res = await self.db.fetch_all("SELECT acc_id FROM broker_accounts")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["acc_id"], "RECOVER_TEST")

if __name__ == '__main__':
    unittest.main()