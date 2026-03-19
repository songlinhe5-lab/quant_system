import unittest
from unittest.mock import patch, MagicMock
import asyncio

from futu import RET_OK

from src.plugins.tools.alpha_tools import OrderBookImbalanceTool
# 假设您的项目根目录在 sys.path 中，这里按之前的路径引用

class TestOrderBookImbalanceTool(unittest.IsolatedAsyncioTestCase):
    """
    ⚖️ 盘口失衡探测器 (OrderBookImbalanceTool) 核心逻辑单元测试
    """
    def setUp(self):
        # 🌟 核心拦截：在实例化工具前，先 Patch 掉全局的 FutuClient 单例门面
        self.patcher = patch('src.plugins.tools.alpha_tools.FutuClient')
        self.mock_futu_class = self.patcher.start()
        
        # 拿到伪造的单例实例
        self.mock_futu_instance = self.mock_futu_class.return_value
        
        # 实例化被测工具
        self.tool = OrderBookImbalanceTool()

    def tearDown(self):
        # 测试结束后停止拦截，避免污染其他测试
        self.patcher.stop()

    async def test_execute_not_connected(self):
        """测试场景：富途物理连接断开时的拦截防御"""
        # 模拟连接未就绪
        self.mock_futu_instance.is_connected = False
        
        result = await self.tool.execute("HK.00700")
        
        # 验证是否触发了安全警报
        self.assertIn("物理通道未连接", result)
        self.assertIn("暂缓建仓", result)
        # 确保没有发起实际的底层调用
        self.mock_futu_instance.get_order_book.assert_not_called()

    async def test_execute_api_failure(self):
        """测试场景：API 查询报错（如未订阅权限或退市）"""
        self.mock_futu_instance.is_connected = True
        # 模拟 get_order_book 返回错误状态
        self.mock_futu_instance.get_order_book.return_value = (-1, "No permission for this market")
        
        result = await self.tool.execute("US.UNKNOWN")
        
        self.assertIn("盘口获取失败", result)
        self.assertIn("No permission", result)

    async def test_execute_no_liquidity(self):
        """测试场景：盘口彻底没有挂单（如休市期间或停牌）"""
        self.mock_futu_instance.is_connected = True
        # 模拟返回的 10 档盘口为空
        mock_data = {'Ask': [], 'Bid': []}
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        result = await self.tool.execute("US.HALT")
        
        self.assertIn("无流动性挂单", result)
        self.assertIn("停牌", result)

    async def test_execute_high_ask_imbalance(self):
        """测试场景：天量卖单压盘（诱多接飞刀陷阱），触发红色警报"""
        self.mock_futu_instance.is_connected = True
        # 模拟 Ask (卖单) 极多，Bid (买单) 极少。数据结构为 [价格, 股数, 订单数]
        mock_data = {
            'Ask': [(100.0, 95000, 10)], 
            'Bid': [(99.0, 5000, 2)]
        }
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        result = await self.tool.execute("US.TRAP")
        
        # 计算失衡率应为: (95000 - 5000) / 100000 = 0.90 (> 0.6)
        self.assertIn("Imbalance Ratio", result)
        self.assertIn("+0.90", result)
        self.assertIn("🔴", result)
        self.assertIn("天量卖单压盘", result)
        self.assertIn("取消买入", result)

    async def test_execute_high_bid_imbalance(self):
        """测试场景：巨量买单托盘（突破安全垫），触发绿色建议"""
        self.mock_futu_instance.is_connected = True
        mock_data = {
            'Ask': [(100.0, 10000, 3)], 
            'Bid': [(99.0, 90000, 15)]
        }
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        result = await self.tool.execute("US.SAFE")
        
        # 计算失衡率应为: (10000 - 90000) / 100000 = -0.80 (< -0.6)
        self.assertIn("-0.80", result)
        self.assertIn("🟢", result)
        self.assertIn("巨量买单托盘", result)
        self.assertIn("确认买入", result)

    async def test_execute_neutral_imbalance(self):
        """测试场景：盘口多空均衡，无明显操控迹象"""
        self.mock_futu_instance.is_connected = True
        mock_data = {
            'Ask': [(100.0, 50000, 5)], 
            'Bid': [(99.0, 48000, 6)]
        }
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        result = await self.tool.execute("US.NORMAL")
        
        # 计算失衡率应为: (50000 - 48000) / 98000 = +0.02
        self.assertIn("+0.02", result)
        self.assertIn("⚪", result)
        self.assertIn("多空力量相对均衡", result)

    async def test_execute_exception_handling(self):
        """测试场景：底层调用抛出未捕获的严重异常（网络闪断、序列化错误等）"""
        self.mock_futu_instance.is_connected = True
        # 强行抛出异常
        self.mock_futu_instance.get_order_book.side_effect = Exception("TCP Socket Timeout")
        
        result = await self.tool.execute("US.CRASH")
        
        self.assertIn("盘口探测器发生异常", result)
        self.assertIn("无法提供微观结构参考", result)

if __name__ == '__main__':
    unittest.main()