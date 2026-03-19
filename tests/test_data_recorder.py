import unittest
from unittest.mock import MagicMock, AsyncMock, patch
import asyncio
import time
import json

# 假设模块路径，请根据实际项目结构微调
from src.plugins.portfolio.data_recorder import DataRecorder

class TestDataRecorder(unittest.IsolatedAsyncioTestCase):
    """
    💽 数据刻录机 (DataRecorder) 单元测试
    覆盖：新闻降级处理、RPC 记忆检索、AI 脏决策过滤、订单信号血缘映射等核心落盘逻辑。
    """
    
    async def asyncSetUp(self):
        # 1. 伪造事件总线与系统上下文
        self.event_bus = MagicMock()
        self.context = MagicMock()
        self.context.now_ts = time.time()
        
        # 2. 挂载 DataRecorder 并拦截底层的 DatabaseManager
        with patch('src.plugins.portfolio.data_recorder.DatabaseManager') as MockDBClass:
            self.mock_db = MockDBClass.return_value
            # 全部替换为异步 Mock
            self.mock_db.init_tables = AsyncMock()
            self.mock_db.insert_market_news = AsyncMock(return_value=True)
            self.mock_db.insert_system_telemetry = AsyncMock(return_value=True)
            self.mock_db.fetch_all = AsyncMock(return_value=[{"lesson_extracted": "Buy the dip", "pnl_percentage": 5.0}])
            self.mock_db.insert_ai_memory = AsyncMock(return_value=True)
            self.mock_db.insert_trade_ledger = AsyncMock(return_value=True)
            self.mock_db.update_ai_memory_execution = AsyncMock(return_value=True)
            self.mock_db.upsert_broker_account = AsyncMock(return_value=True)
            self.mock_db.insert_account_history = AsyncMock(return_value=True)
            
            self.recorder = DataRecorder(event_bus=self.event_bus, context=self.context)
            
            # 强制替换内置的 DB Manager
            self.recorder.db_manager = self.mock_db

    async def asyncTearDown(self):
        await self.recorder.shutdown()

    # ==========================================
    # 📰 新闻情报落盘测试 (on_news)
    # ==========================================
    async def test_on_news_fresh_and_translation_fallback(self):
        """测试场景：处理新鲜新闻，验证翻译字段缺失时的安全降级回退"""
        mock_news = MagicMock()
        mock_news.symbol = "US.NVDA"
        mock_news.title = "Nvidia releases new chip"
        mock_news.content = "Awesome content"
        mock_news.source = "Finnhub"
        mock_news.published_ts = time.time() - 1000  # 1000秒前，属于新鲜数据 (未超过21600)
        
        # 模拟由于大模型翻译异常导致 translated_title 为 None
        mock_news.translated_title = None 
        mock_news.translated_content = ""
        
        await self.recorder.on_news(mock_news)
        
        # 验证落盘参数
        self.mock_db.insert_market_news.assert_called_once()
        call_data = self.mock_db.insert_market_news.call_args[0][0]
        
        self.assertEqual(call_data["symbol"], "US.NVDA")
        self.assertEqual(call_data["is_stale"], 0)
        # 🌟 核心验证：翻译失败时，英文原标题成功顶上，防止数据库写入 NULL
        self.assertEqual(call_data["translated_title"], "Nvidia releases new chip")

    async def test_on_news_stale_data(self):
        """测试场景：处理远古滞后新闻，验证 is_stale 的计算是否准确"""
        mock_news = MagicMock()
        mock_news.published_ts = time.time() - 30000  # 超过 6 小时 (21600秒)
        mock_news.translated_title = "已翻译标题"
        mock_news.title = "Old Title"
        
        await self.recorder.on_news(mock_news)
        
        call_data = self.mock_db.insert_market_news.call_args[0][0]
        # 🌟 核心验证：超过 6 小时的新闻被正确打上过时烙印
        self.assertEqual(call_data["is_stale"], 1)
        self.assertEqual(call_data["translated_title"], "已翻译标题")

    # ==========================================
    # 🧠 AI 决策清洗测试 (on_ai_decision)
    # ==========================================
    async def test_on_ai_decision_normal(self):
        """测试场景：常规 AI 决策落盘"""
        mock_decision = MagicMock()
        mock_decision.event_id = "EV_123"
        mock_decision.source_plugin = "CIO"
        mock_decision.symbol = "US.AAPL"
        mock_decision.action = "BUY"
        mock_decision.confidence = 88.5
        mock_decision.original_reasoning = "技术面与宏观共振"
        mock_decision.features_json = '{"RSI": 30}'
        mock_decision.timestamp = time.time()

        await self.recorder.on_ai_decision(mock_decision)
        
        self.mock_db.insert_ai_memory.assert_called_once()
        call_data = self.mock_db.insert_ai_memory.call_args[0][0]
        self.assertEqual(call_data["action"], "BUY")
        self.assertEqual(call_data["features_json"], '{"RSI": 30}')

    async def test_on_ai_decision_system_failure_filter(self):
        """测试场景：网络崩溃导致的大模型输出超时/报错，测试系统异常脏数据隔离机制"""
        mock_decision = MagicMock()
        mock_decision.event_id = "EV_ERR"
        mock_decision.symbol = "US.TSLA"
        mock_decision.action = "HOLD"
        mock_decision.confidence = 0.0  # 特征 1：自信心归零
        mock_decision.original_reasoning = "Network Error: Timeout" # 特征 2：原由包含 Error
        mock_decision.features_json = '{"RSI": 50}'
        
        await self.recorder.on_ai_decision(mock_decision)
        
        call_data = self.mock_db.insert_ai_memory.call_args[0][0]
        # 🌟 核心验证：脏数据过滤发挥作用，强行重写了行为，并打上了 is_error 标签
        self.assertEqual(call_data["action"], "SYSTEM_ERROR")
        features_dict = json.loads(call_data["features_json"])
        self.assertTrue(features_dict.get("is_error"))
        self.assertIn("Network Error", features_dict.get("error_msg"))

    # ==========================================
    # 🔗 订单血缘追踪机制测试 (on_order -> on_fill)
    # ==========================================
    async def test_order_to_fill_bloodline_mapping(self):
        """测试场景：验证从发送订单到真实成交时，系统能否将真实发票绑定回 AI 思考信号 (Signal)"""
        
        # 1. 产生意向订单 (记录血缘关联)
        mock_order = MagicMock()
        mock_order.event_id = "ORD_001"
        mock_order.signal_id = "SIG_999"
        
        await self.recorder.on_order(mock_order)
        
        # 验证内部字典是否已挂载该血缘
        self.assertIn("ORD_001", self.recorder._order_to_signal)
        self.assertEqual(self.recorder._order_to_signal["ORD_001"], "SIG_999")
        
        # 2. 券商返回了真实成交的发票 (FillEvent)
        mock_fill = MagicMock()
        mock_fill.order_id = "ORD_001"
        mock_fill.account_id = "FUTU_888"
        mock_fill.symbol = "US.MSFT"
        mock_fill.action.name = "BUY"
        mock_fill.filled_price = 400.0
        mock_fill.filled_quantity = 100
        mock_fill.timestamp = time.time()
        
        await self.recorder.on_fill(mock_fill)
        
        # 验证交易明细是否写入账本
        self.mock_db.insert_trade_ledger.assert_called_once()
        
        # 🌟 核心验证：系统是否通过 order_id 找回了 signal_id，并更新了海马体执行记录！
        self.mock_db.update_ai_memory_execution.assert_called_once_with(
            "SIG_999", "FUTU_888", "ORD_001"
        )
        
        # 验证用完的血缘缓存是否已安全清理，防范内存泄露
        self.assertNotIn("ORD_001", self.recorder._order_to_signal)

    # ==========================================
    # 🔍 RPC 查询服务测试 (on_memory_query_request)
    # ==========================================
    async def test_on_memory_query_request_success(self):
        """测试场景：响应外部组件通过事件总线发起的 RAG 经验检索"""
        mock_req = MagicMock()
        mock_req.query_type = "RAG_LESSONS"
        mock_req.correlation_id = "REQ_ABC_123"
        
        await self.recorder.on_memory_query_request(mock_req)
        
        # 验证是否查询了底层数据库
        self.mock_db.fetch_all.assert_called_once()
        
        # 验证是否向事件总线抛回了带数据的响应
        self.event_bus.publish.assert_called_once()
        published_event = self.event_bus.publish.call_args[0][0]
        
        # 🌟 核心验证：correlation_id (关联身份牌) 必须原样奉还，且承载了查询数据
        self.assertEqual(published_event.correlation_id, "REQ_ABC_123")
        self.assertTrue(published_event.success)
        self.assertEqual(published_event.data[0]["lesson_extracted"], "Buy the dip")

if __name__ == '__main__':
    unittest.main()