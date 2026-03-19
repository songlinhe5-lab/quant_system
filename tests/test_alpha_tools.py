import asyncio
import unittest
from unittest.mock import patch, PropertyMock

from futu import RET_OK
# 假设这些工具被存放在 alpha_tools 模块中，请根据您的实际目录微调
from src.plugins.tools.alpha_tools import ShortSqueezeScannerTool, OrderBookImbalanceTool

# ==========================================
# 🩳 散户逼空扫描仪 (ShortSqueezeScannerTool) 单元测试
# ==========================================
class TestShortSqueezeScannerTool(unittest.IsolatedAsyncioTestCase):
    """
    测试做空比例提取、多语言诊断以及异常拦截
    """
    
    @patch("src.plugins.tools.alpha_tools.yf.Ticker")
    async def test_high_short_squeeze_zh(self, mock_ticker_class):
        """测试场景：中文模式下，发现高危逼空状态 (做空比例>15%，回补天数>3)"""
        tool = ShortSqueezeScannerTool(language="zh")
        
        # 伪造 yfinance 的 info 字典
        mock_info = {
            'shortPercentOfFloat': 0.25, # 25% 的高做空比例
            'shortRatio': 5.0,           # 5 天回补期
            'sharesShort': 10000000
        }
        mock_ticker_instance = mock_ticker_class.return_value
        mock_ticker_instance.info = mock_info
        
        result = await tool.execute("US.GME")
        
        self.assertIn("25.00%", result)
        self.assertIn("5.0 天", result)
        self.assertIn("空头踩踏逼空", result)
        self.assertIn("建议顺势做多", result)

    @patch("src.plugins.tools.alpha_tools.yf.Ticker")
    async def test_low_short_interest_en(self, mock_ticker_class):
        """测试场景：英文模式下，做空比例极低，属于真实买盘"""
        tool = ShortSqueezeScannerTool(language="en")
        
        mock_info = {
            'shortPercentOfFloat': 0.02, # 仅 2%
            'shortRatio': 1.0,
            'sharesShort': 500000
        }
        mock_ticker_instance = mock_ticker_class.return_value
        mock_ticker_instance.info = mock_info
        
        result = await tool.execute("US.AAPL")
        
        self.assertIn("2.00%", result)
        self.assertIn("genuine buying pressure", result)
        self.assertIn("Diagnostic Advice", result)

    @patch("src.plugins.tools.alpha_tools.yf.Ticker")
    async def test_api_exception_fallback(self, mock_ticker_class):
        """测试场景：雅虎财经 API 崩溃时的异常捕获"""
        tool = ShortSqueezeScannerTool(language="zh")
        
        mock_ticker_instance = mock_ticker_class.return_value
        # 🌟 修复：直接使用显式导入的 PropertyMock，消除 Pylance 警告
        type(mock_ticker_instance).info = PropertyMock(side_effect=Exception("Connection Timeout"))
        
        result = await tool.execute("US.UNKNOWN")
        
        self.assertIn("Error", result)
        self.assertIn("Connection Timeout", result)


# ==========================================
# ⚖️ 盘口失衡探测器 (OrderBookImbalanceTool) 单元测试
# ==========================================
class TestOrderBookImbalanceTool(unittest.IsolatedAsyncioTestCase):
    """
    测试 LV2 订单簿盘口失衡率计算、多语言建议及富途单例门面的交互
    """
    def setUp(self):
        # 🌟 核心拦截：在实例化工具前，先 Patch 掉依赖的 FutuClient 全局单例
        self.patcher = patch('src.plugins.tools.alpha_tools.FutuClient')
        self.mock_futu_class = self.patcher.start()
        self.mock_futu_instance = self.mock_futu_class.return_value
        
    def tearDown(self):
        self.patcher.stop()

    async def test_unconnected_warning_zh(self):
        """测试场景：中文模式下，富途底层通道未连接时的安全拦截"""
        self.mock_futu_instance.is_connected = False
        tool = OrderBookImbalanceTool(language="zh")
        
        result = await tool.execute("HK.00700")
        
        self.assertIn("物理通道未连接", result)
        self.assertIn("暂缓建仓", result)
        self.mock_futu_instance.get_order_book.assert_not_called()

    async def test_ask_wall_imbalance_zh(self):
        """测试场景：中文模式下，遭遇天量卖单压盘（诱多陷阱）"""
        self.mock_futu_instance.is_connected = True
        # 伪造盘口数据: Ask (卖盘) 极多，Bid (买盘) 极少。数据结构 [价格, 数量, 笔数]
        mock_data = {
            'Ask': [(100.0, 95000, 10)], 
            'Bid': [(99.0, 5000, 2)]
        }
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        tool = OrderBookImbalanceTool(language="zh")
        result = await tool.execute("US.TRAP")
        
        # 失衡率 = (95000 - 5000) / 100000 = 0.90 (>0.6)
        self.assertIn("+0.90", result)
        self.assertIn("🔴", result)
        self.assertIn("天量卖单压盘", result)
        self.assertIn("诱多接飞刀", result)

    async def test_bid_wall_imbalance_en(self):
        """测试场景：英文模式下，遭遇巨量买单托盘（强力支撑）"""
        self.mock_futu_instance.is_connected = True
        mock_data = {
            'Ask': [(100.0, 10000, 3)], 
            'Bid': [(99.0, 90000, 15)]
        }
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        tool = OrderBookImbalanceTool(language="en")
        result = await tool.execute("US.SAFE")
        
        # 失衡率 = (10000 - 90000) / 100000 = -0.80 (<-0.6)
        self.assertIn("-0.80", result)
        self.assertIn("🟢", result)
        self.assertIn("MASSIVE Bid support", result)
        self.assertIn("[CONFIRM BUY]", result)

    async def test_neutral_imbalance_en(self):
        """测试场景：英文模式下，多空力量均衡"""
        self.mock_futu_instance.is_connected = True
        mock_data = {
            'Ask': [(100.0, 50000, 5)], 
            'Bid': [(99.0, 48000, 6)]
        }
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        tool = OrderBookImbalanceTool(language="en")
        result = await tool.execute("US.NORMAL")
        
        # 失衡率 = (50000 - 48000) / 98000 = +0.02
        self.assertIn("+0.02", result)
        self.assertIn("⚪", result)
        self.assertIn("relatively balanced", result)

    async def test_no_liquidity_zh(self):
        """测试场景：非交易时段，盘口完全无挂单"""
        self.mock_futu_instance.is_connected = True
        mock_data = {'Ask': [], 'Bid': []}
        self.mock_futu_instance.get_order_book.return_value = (RET_OK, mock_data)
        
        tool = OrderBookImbalanceTool(language="zh")
        result = await tool.execute("US.HALT")
        
        self.assertIn("无流动性挂单", result)
        self.assertIn("停牌", result)

    async def test_api_failure_en(self):
        """测试场景：富途接口调用失败（例如无权限）"""
        self.mock_futu_instance.is_connected = True
        self.mock_futu_instance.get_order_book.return_value = (-1, "No permission for this market")
        
        tool = OrderBookImbalanceTool(language="en")
        result = await tool.execute("US.UNKNOWN")
        
        self.assertIn("Failed to fetch order book", result)
        self.assertIn("No permission", result)

    async def test_exception_handling_zh(self):
        """测试场景：底层代码因网络断开等原因抛出严重异常"""
        self.mock_futu_instance.is_connected = True
        self.mock_futu_instance.get_order_book.side_effect = Exception("TCP Socket Timeout")
        
        tool = OrderBookImbalanceTool(language="zh")
        result = await tool.execute("US.CRASH")
        
        self.assertIn("盘口探测器发生异常", result)

if __name__ == '__main__':
    unittest.main()