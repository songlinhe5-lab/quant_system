import unittest
from unittest.mock import MagicMock, patch, PropertyMock
import asyncio
import pandas as pd
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from futu import RET_OK, SubType

# 🌟 导入待测组件 (请确保路径与您的项目结构一致)
from src.plugins.clients.futu.futu_lv2_client import FutuLV2Client, FutuLV2QuoteHandler

class TestFutuLV2QuoteHandler(unittest.IsolatedAsyncioTestCase):
    """
    🧪 1. Handler 逻辑测试 (底层 C++ 回调解析器)
    重点：验证数据清洗、跨时区转换、高频环境下的 DataFrame 字典化处理。
    """
    async def asyncSetUp(self):
        self.mock_callback = MagicMock()
        # 🌟 必须在 IsolatedAsyncioTestCase 中获取真实的运行循环
        self.loop = asyncio.get_running_loop()
        self.handler = FutuLV2QuoteHandler(self.mock_callback, self.loop)

    async def test_handler_dispatch_df_logic(self):
        """测试场景：验证 Handler 是否能高效处理来自富途的 DataFrame 推送数据"""
        # 1. 模拟富途典型的多行推送 (混合港美股)
        mock_df = pd.DataFrame([
            {
                'code': 'HK.00700', 'last_price': 400.2, 'volume': 1000,
                'data_date': '2026-03-19', 'data_time': '10:00:00'
            },
            {
                'code': 'US.NVDA', 'last_price': 900.5, 'volume': 500,
                'data_date': '2026-03-19', 'data_time': '21:30:00'
            }
        ])
        
        recv_time = 1742400000.0  # 模拟网络包物理接收时间
        
        # 2. 拦截分发到 asyncio 的 threadsafe 调用
        with patch.object(self.loop, 'call_soon_threadsafe') as mock_dispatch:
            # 模拟底层回调触发
            # 伪造一个能返回 (RET_OK, data) 的响应包产物
            self.handler._extract_and_dispatch(mock_df.iloc[0].to_dict(), recv_time)
            self.handler._extract_and_dispatch(mock_df.iloc[1].to_dict(), recv_time)
            
            self.assertEqual(mock_dispatch.call_count, 2)
            
            # 3. 校验港股时间戳 (北京时区)
            hk_call = mock_dispatch.call_args_list[0][0]
            expected_hk_ts = datetime(2026, 3, 19, 10, 0, 0, tzinfo=ZoneInfo('Asia/Shanghai')).timestamp()
            self.assertEqual(hk_call[1], 'HK.00700')
            self.assertEqual(hk_call[4], expected_hk_ts)
            
            # 4. 校验美股时间戳 (美东时区)
            us_call = mock_dispatch.call_args_list[1][0]
            expected_us_ts = datetime(2026, 3, 19, 21, 30, 0, tzinfo=ZoneInfo('US/Eastern')).timestamp()
            self.assertEqual(us_call[4], expected_us_ts)

    async def test_handler_invalid_date_graceful_fallback(self):
        """测试场景：当富途返回 N/A 或异常时间字符串时，系统不应崩溃"""
        bad_row = {'code': 'US.AAPL', 'data_date': 'N/A', 'data_time': '12:00:00'}
        
        with patch.object(self.loop, 'call_soon_threadsafe') as mock_dispatch:
            self.handler._extract_and_dispatch(bad_row, time.time())
            
            # 即使时间解析失败，也应尝试分发（real_timestamp 为 None）
            mock_dispatch.assert_called_once()
            self.assertIsNone(mock_dispatch.call_args[0][4])


class TestFutuLV2Client(unittest.IsolatedAsyncioTestCase):
    """
    🧪 2. FutuLV2Client 业务链路测试
    重点：物理连接建立、订阅生命周期管理、同步阻塞接口转异步包装。
    """
    async def asyncSetUp(self):
        self.host = "127.0.0.1"
        self.port = 11111
        self.client = FutuLV2Client(self.host, self.port)

    async def asyncTearDown(self):
        # 确保 Patch 作用域外不残留垃圾引用
        with patch('src.plugins.clients.futu.futu_lv2_client.OpenQuoteContext.close'):
            self.client.close()

    @patch('src.plugins.clients.futu.futu_lv2_client.OpenQuoteContext')
    async def test_client_connect_and_handler_setup(self, mock_ctx_class):
        """测试场景：成功建立物理连接，并正确注册自定义 Handler"""
        mock_instance = mock_ctx_class.return_value
        mock_instance.set_handler = MagicMock()
        
        # 注册回调以便触发 Handler 实例化
        self.client.set_callback(lambda *args: print(args))
        
        # 执行连接 (同步转异步测试)
        success = self.client.connect()
        
        self.assertTrue(success)
        self.assertTrue(self.client.is_connected)
        # 验证是否在连接瞬间挂载了我们的拦截器
        mock_instance.set_handler.assert_called_once()

    @patch('src.plugins.clients.futu.futu_lv2_client.OpenQuoteContext')
    async def test_client_subscribe_success(self, mock_ctx_class):
        """测试场景：验证订阅逻辑，确保 RET_OK 时返回 True"""
        mock_instance = mock_ctx_class.return_value
        mock_instance.subscribe = MagicMock(return_value=(RET_OK, pd.DataFrame()))
        
        self.client.is_connected = True
        self.client.quote_ctx = mock_instance
        
        symbols = ["HK.00700", "US.NVDA"]
        result = self.client.subscribe(symbols)
        
        self.assertTrue(result)
        mock_instance.subscribe.assert_called_with(symbols, [SubType.QUOTE], is_first_push=True)

    @patch('src.plugins.clients.futu.futu_lv2_client.OpenQuoteContext')
    async def test_client_get_order_book_flow(self, mock_ctx_class):
        """测试场景：提取深度盘口数据，验证数据包透传"""
        mock_instance = mock_ctx_class.return_value
        fake_order_book = {'Ask': [[100.0, 1000, 1]], 'Bid': [[99.0, 5000, 1]]}
        mock_instance.get_order_book = MagicMock(return_value=(RET_OK, fake_order_book))
        
        self.client.is_connected = True
        self.client.quote_ctx = mock_instance
        
        ret, data = self.client.get_order_book("US.TSLA", num=5)
        
        self.assertEqual(ret, RET_OK)
        self.assertEqual(data['Ask'][0][0], 100.0)
        mock_instance.get_order_book.assert_called_with("US.TSLA", num=5)

    @patch('src.plugins.clients.futu.futu_lv2_client.OpenQuoteContext')
    async def test_client_history_kline_request(self, mock_ctx_class):
        """测试场景：请求历史 K 线，验证全参数透传"""
        mock_instance = mock_ctx_class.return_value
        mock_instance.request_history_kline = MagicMock(return_value=(RET_OK, pd.DataFrame(), None))
        
        self.client.is_connected = True
        self.client.quote_ctx = mock_instance
        
        # 模拟 Provider 的典型调用
        ret, data, key = self.client.request_history_kline(
            "AAPL", "2023-01-01", "2023-01-10", "K_1M", "AU_NONE", 100
        )
        
        self.assertEqual(ret, RET_OK)
        mock_instance.request_history_kline.assert_called_with(
            "AAPL", start="2023-01-01", end="2023-01-10", ktype="K_1M", 
            autype="AU_NONE", max_count=100, page_req_key=None
        )

    @patch('src.plugins.clients.futu.futu_lv2_client.OpenQuoteContext')
    async def test_client_close_resource_cleanup(self, mock_ctx_class):
        """测试场景：验证安全退出的资源释放逻辑"""
        mock_instance = mock_ctx_class.return_value
        self.client.is_connected = True
        self.client.quote_ctx = mock_instance
        
        self.client.close()
        
        self.assertFalse(self.client.is_connected)
        self.assertIsNone(self.client.quote_ctx)
        mock_instance.close.assert_called_once()

if __name__ == '__main__':
    unittest.main()