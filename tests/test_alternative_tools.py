import unittest
from unittest.mock import MagicMock, patch
import pandas as pd
import numpy as np
import asyncio

# 假设您的代码在 src/plugins/tools/alternative_tools.py
from src.plugins.tools.alternative_tools import (
    UnusualOptionsScannerTool,
    DarkPoolBlockTradeTool,
    SupplyChainRippleTool
)

class TestAlternativeTools(unittest.IsolatedAsyncioTestCase):
    """
    🔬 另类数据套利工具箱 (Alternative Tools) 单元测试
    覆盖：异常期权扫单、暗池大宗交易足迹、供应链跨时空套利。
    """

    # ==========================================
    # 🌪️ 异常期权大单雷达测试
    # ==========================================
    @patch("src.plugins.tools.alternative_tools.yf.Ticker")
    async def test_unusual_options_scanner_success_zh(self, mock_ticker_class):
        """测试场景：成功探测到看涨与看跌期权的异常放量扫单 (中文)"""
        tool = UnusualOptionsScannerTool(language="zh")
        
        # 伪造期权链数据
        mock_instance = mock_ticker_class.return_value
        mock_instance.options = ["2026-03-20"]
        
        mock_chain = MagicMock()
        # Call 异动：Volume=5000, OI=1000 (5倍放量，>3倍阈值且绝对量>1000)
        mock_chain.calls = pd.DataFrame({
            'strike': [150.0], 'volume': [5000], 'openInterest': [1000]
        })
        # Put 异动：Volume=4000, OI=500 (8倍放量)
        mock_chain.puts = pd.DataFrame({
            'strike': [140.0], 'volume': [4000], 'openInterest': [500]
        })
        
        mock_instance.option_chain.return_value = mock_chain
        
        result = await tool.execute(symbol="US.AAPL")
        
        self.assertIn("CALL 扫单", result)
        self.assertIn("5.0 倍", result)
        self.assertIn("PUT 砸盘", result)
        self.assertIn("8.0 倍", result)
        self.assertIn("真金白银押注单边方向", result)

    @patch("src.plugins.tools.alternative_tools.yf.Ticker")
    async def test_unusual_options_no_anomalies_en(self, mock_ticker_class):
        """测试场景：期权成交平淡，未探测到机构异动 (英文)"""
        tool = UnusualOptionsScannerTool(language="en")
        
        mock_instance = mock_ticker_class.return_value
        mock_instance.options = ["2026-03-20"]
        
        mock_chain = MagicMock()
        # 平淡的交易：Volume 小于 OI，或绝对量太小 (<1000)
        mock_chain.calls = pd.DataFrame({'strike': [150.0], 'volume': [500], 'openInterest': [1000]})
        mock_chain.puts = pd.DataFrame({'strike': [140.0], 'volume': [2000], 'openInterest': [2000]})
        mock_instance.option_chain.return_value = mock_chain
        
        result = await tool.execute(symbol="AAPL")
        
        self.assertIn("No obvious institutional abnormal option sweeps detected", result)

    @patch("src.plugins.tools.alternative_tools.yf.Ticker")
    async def test_unusual_options_unsupported(self, mock_ticker_class):
        """测试场景：目标股票不支持期权交易"""
        tool = UnusualOptionsScannerTool(language="zh")
        
        mock_instance = mock_ticker_class.return_value
        # 返回空的 options 列表
        mock_instance.options = []
        
        result = await tool.execute(symbol="HK.00700")
        
        self.assertIn("不支持期权交易或无数据", result)

    # ==========================================
    # 🐋 暗池大宗交易追踪器测试
    # ==========================================
    @patch("src.plugins.tools.alternative_tools.yf.download")
    async def test_dark_pool_prints_detected_zh(self, mock_download):
        """测试场景：探测到百万级暗池平价成交 (判定为吸筹与派发)"""
        tool = DarkPoolBlockTradeTool(language="zh")
        
        # 构造日内 K 线数据
        # 正常量大约为 10000。我们插入两个 100000 股的异动量 (是平均量的数倍)
        # body_pct = abs(Close-Open)/Open < 0.2% 才能被判定为平价暗池
        volumes = [10000] * 10
        volumes[0] = 100000  # 异动点 1
        volumes[1] = 100000  # 异动点 2
        
        opens = [100.0] * 10
        closes = [100.1] * 10 # 波动率 0.1% < 0.2%
        
        # 将最新价（即末尾 K 线）设为 110.0 作为参考基准
        opens[-1] = 110.0
        closes[-1] = 110.0
        
        # 异动点 1：价格 100.1 < 现价 110.0 -> 判定为吸筹 (Accumulation)
        # 异动点 2：价格 120.1 > 现价 110.0 -> 判定为派发 (Distribution)
        opens[1] = 120.0
        closes[1] = 120.1
        
        mock_df = pd.DataFrame({
            'Open': opens,
            'Close': closes,
            'Volume': volumes
        }, index=pd.date_range("2026-03-19 10:00", periods=10, freq="15min"))
        
        mock_download.return_value = mock_df
        
        result = await tool.execute(symbol="US.TSLA")
        
        self.assertIn("隐秘吸筹", result)
        self.assertIn("100.10", result)
        self.assertIn("派发出货", result)
        self.assertIn("120.10", result)
        self.assertIn("暗池成本线上方", result)

    @patch("src.plugins.tools.alternative_tools.yf.download")
    async def test_dark_pool_no_prints_en(self, mock_download):
        """测试场景：行情波动正常，未探测到大宗滞涨 K 线 (英文)"""
        tool = DarkPoolBlockTradeTool(language="en")
        
        # 构造正常 K 线，无极端放量
        mock_df = pd.DataFrame({
            'Open': [100.0] * 10,
            'Close': [100.1] * 10,
            'Volume': [10000] * 10
        }, index=pd.date_range("2026-03-19 10:00", periods=10, freq="15min"))
        
        mock_download.return_value = mock_df
        
        result = await tool.execute(symbol="MSFT")
        
        self.assertIn("No obvious dark pool block trade footprints", result)

    # ==========================================
    # 🔗 供应链涟漪传导分析仪测试
    # ==========================================
    async def test_supply_chain_ripple_success_zh(self):
        """测试场景：命中英伟达供应链图谱，返回降维打击策略"""
        tool = SupplyChainRippleTool(language="zh")
        
        result = await tool.execute(symbol="US.NVDA")
        
        # 验证是否正确牵出 TSM, VRT 等供应链节点
        self.assertIn("TSM", result)
        self.assertIn("唯一先进制程代工", result)
        self.assertIn("VRT", result)
        self.assertIn("液冷/电源龙头", result)
        self.assertIn("吃满滞后补涨的 Alpha 收益", result)

    async def test_supply_chain_ripple_success_en(self):
        """测试场景：命中苹果供应链图谱，英文输出角色描述"""
        tool = SupplyChainRippleTool(language="en")
        
        result = await tool.execute(symbol="AAPL")
        
        self.assertIn("TSM", result)
        self.assertIn("Core Chip Foundry", result)
        self.assertIn("SWKS", result)
        self.assertIn("RF Front-end", result)
        self.assertIn("highest Beta", result)

    async def test_supply_chain_ripple_not_found(self):
        """测试场景：未收录的冷门标的防降级机制"""
        tool = SupplyChainRippleTool(language="zh")
        
        result = await tool.execute(symbol="SOME_RANDOM_STOCK")
        
        self.assertIn("知识图谱暂未收录", result)
        self.assertIn("常规动量策略", result)

if __name__ == '__main__':
    unittest.main()