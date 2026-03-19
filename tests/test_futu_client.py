import unittest
from unittest.mock import MagicMock, patch, PropertyMock
import asyncio
import pandas as pd
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from futu import RET_OK, SubType

# 🌟 导入门面类、子系统类及拦截器
from src.plugins.clients.futu.futu_client import FutuClient
from src.plugins.clients.futu.futu_lv2_client import FutuLV2Client, FutuLV2QuoteHandler

class TestFutuClient(unittest.IsolatedAsyncioTestCase):
    """
    🧪 3. FutuClient 门面类测试 (核心 Singleton Facade)
    验证单例唯一性、门面代理路由是否分毫不差。
    """
    def setUp(self):
        # 🌟 关键：强制重置单例状态，确保测试用例之间的物理隔离
        FutuClient._instance = None
        FutuClient._initialized = False

    def test_singleton_behavior(self):
        """测试场景：验证单例模式是否生效，多次实例化应返回同一对象"""
        with patch('src.plugins.clients.futu.futu_client.FutuLV2Client'):
            c1 = FutuClient(host="127.0.0.1", port=11111)
            c2 = FutuClient(host="192.168.1.1", port=22222)
            
            self.assertIs(c1, c2)
            # 第一次初始化的参数应该被保留
            self.assertEqual(c1.host, "127.0.0.1")

    @patch('src.plugins.clients.futu.futu_client.FutuLV2Client')
    def test_facade_delegation(self, MockLV2):
        """测试场景：验证门面模式的代理接口是否正确路由到底层子系统"""
        client = FutuClient()
        mock_lv2_inst = MockLV2.return_value
        
        # 1. 测试连接代理
        client.connect()
        mock_lv2_inst.connect.assert_called_once()
        
        # 2. 测试订阅代理
        syms = ["HK.00700", "US.NVDA"]
        client.subscribe(syms)
        mock_lv2_inst.subscribe.assert_called_with(syms)
        
        # 3. 测试回调注册代理
        cb = lambda x: x
        client.set_callback(cb)
        mock_lv2_inst.set_callback.assert_called_with(cb)
        
        # 4. 测试 K 线历史请求代理 (全参数透传验证)
        client.request_history_kline("AAPL", "2023-01-01", "2023-01-10", "K_1M", "AU_NONE", 50)
        mock_lv2_inst.request_history_kline.assert_called_with(
            "AAPL", "2023-01-01", "2023-01-10", "K_1M", "AU_NONE", 50, None
        )

    @patch('src.plugins.clients.futu.futu_client.FutuLV2Client')
    def test_is_connected_property_proxy(self, MockLV2):
        """测试场景：验证只读属性代理"""
        client = FutuClient()
        # 模拟子系统状态为 True
        MockLV2.return_value.is_connected = True
        self.assertTrue(client.is_connected)
        
        # 模拟子系统状态切换为 False
        MockLV2.return_value.is_connected = False
        self.assertFalse(client.is_connected)

    @patch('src.plugins.clients.futu.futu_client.FutuLV2Client')
    def test_close_resource_cleanup(self, MockLV2):
        """测试场景：验证门面关闭时，子系统资源是否被同步释放"""
        client = FutuClient()
        client.close()
        MockLV2.return_value.close.assert_called_once()

if __name__ == '__main__':
    unittest.main()