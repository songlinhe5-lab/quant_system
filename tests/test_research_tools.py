import unittest
from unittest.mock import MagicMock, patch, mock_open, PropertyMock
import pandas as pd
import numpy as np
import asyncio

# 假设代码存在于 src/plugins/tools/research_tools.py，请根据实际路径调整
from src.plugins.tools.research_tools import (
    LocalResearchTool,
    EarningsConsensusTool,
    InsiderTradingTool,
    format_yf_symbol
)

class TestResearchTools(unittest.IsolatedAsyncioTestCase):
    """
    📚 核心投研工具箱 (Research Tools) 单元测试
    覆盖：本地研报解析、财报预期差提取、高管内幕交易追踪及路由拦截。
    """

    # ==========================================
    # 辅助测试：符号格式化测试
    # ==========================================
    def test_format_yf_symbol(self):
        self.assertEqual(format_yf_symbol("HK.00700"), "0700.HK")
        self.assertEqual(format_yf_symbol("US.AAPL"), "AAPL")
        self.assertEqual(format_yf_symbol("3690"), "3690.HK")
        self.assertEqual(format_yf_symbol("TSLA"), "TSLA")

    # ==========================================
    # 📚 本地深度研报读取器测试 (LocalResearchTool)
    # ==========================================
    @patch("os.path.exists")
    async def test_local_research_no_dir(self, mock_exists):
        """测试场景：未找到本地研报目录"""
        mock_exists.return_value = False
        tool = LocalResearchTool(language="zh")
        
        result = await tool.execute(symbol="US.AAPL")
        self.assertIn("未找到 AAPL 的本地研报目录", result)
        self.assertIn("跳过", result)

    @patch("os.path.exists")
    @patch("glob.glob")
    @patch("builtins.open", new_callable=mock_open, read_data="这是一份关于英伟达的深度看涨研报内容。")
    async def test_local_research_txt_success_zh(self, mock_file, mock_glob, mock_exists):
        """测试场景：成功读取并解析本地 TXT 研报 (中文)"""
        mock_exists.return_value = True
        mock_glob.return_value = ["data/research_reports/NVDA/report_2026.txt"]
        
        tool = LocalResearchTool(language="zh")
        result = await tool.execute(symbol="US.NVDA")
        
        self.assertIn("【NVDA 本地研报摘要】", result)
        self.assertIn("📄 文本研报", result)
        self.assertIn("这是一份关于英伟达的深度看涨研报内容", result)

    # ==========================================
    # 📊 财报预期差分析器测试 (EarningsConsensusTool)
    # ==========================================
    @patch("src.plugins.tools.research_tools.yf.Ticker")
    async def test_earnings_consensus_beat_zh(self, mock_ticker_class):
        """测试场景：财报业绩超预期 (BEAT/中文)"""
        tool = EarningsConsensusTool(language="zh")
        
        # 构造带有 UTC 时区的过去时间索引
        past_dates = pd.date_range(end=pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=1), periods=1)
        mock_df = pd.DataFrame({
            'EPS Estimate': [1.00],
            'Reported EPS': [1.25],  # 实际交付大于预期
            'Surprise(%)': [0.25]
        }, index=past_dates)
        
        mock_instance = mock_ticker_class.return_value
        mock_instance.earnings_dates = mock_df
        
        result = await tool.execute(symbol="AAPL")
        
        self.assertIn("BEAT", result)
        self.assertIn("业绩超预期", result)
        self.assertIn("1.25", result)
        self.assertIn("25.0%", result)

    @patch("src.plugins.tools.research_tools.yf.Ticker")
    async def test_earnings_consensus_miss_en(self, mock_ticker_class):
        """测试场景：财报业绩不及预期 (MISS/英文)"""
        tool = EarningsConsensusTool(language="en")
        
        past_dates = pd.date_range(end=pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=1), periods=1)
        mock_df = pd.DataFrame({
            'EPS Estimate': [2.00],
            'Reported EPS': [1.80],  # 实际交付小于预期
            'Surprise(%)': [-0.10]
        }, index=past_dates)
        
        mock_instance = mock_ticker_class.return_value
        mock_instance.earnings_dates = mock_df
        
        result = await tool.execute(symbol="TSLA")
        
        self.assertIn("MISS", result)
        self.assertIn("Below Expectations", result)
        self.assertIn("-10.0%", result)

    @patch("src.plugins.tools.research_tools.yf.Ticker")
    async def test_earnings_consensus_no_data(self, mock_ticker_class):
        """测试场景：缺乏近期财报数据时的优雅降级"""
        tool = EarningsConsensusTool(language="zh")
        mock_instance = mock_ticker_class.return_value
        mock_instance.earnings_dates = None
        
        result = await tool.execute(symbol="UNKNOWN_SYM")
        self.assertIn("暂无 UNKNOWN_SYM 的近期财报预期差数据", result)

    # ==========================================
    # 🕵️ 高管内幕交易追踪器测试 (InsiderTradingTool)
    # ==========================================
    async def test_insider_trading_route_block_hk(self):
        """测试场景：防区探测 - 拦截非美股，指挥 AI 发起动态 Web 搜索路由"""
        tool = InsiderTradingTool(language="zh")
        
        # 输入港股代码
        result = await tool.execute(symbol="HK.00700")
        
        # 验证防线是否正确拦截，并提供了替代方案
        self.assertIn("系统拦截与动态路由", result)
        self.assertIn("search_web_narrative", result)
        self.assertIn("00700 高管 增持 减持", result)

    @patch("src.plugins.tools.research_tools.yf.Ticker")
    async def test_insider_trading_net_accumulation_zh(self, mock_ticker_class):
        """测试场景：高管大举买入，整体处于吸筹状态 (Accumulation/中文)"""
        tool = InsiderTradingTool(language="zh")
        
        # 伪造最近几笔大额买入交易
        mock_df = pd.DataFrame({
            'Shares': [50000, 10000],
            'Value': [500000, 100000],  # 正数代表真金白银买入
            'Insider': ['Elon Musk', 'Robyn Denholm'],
            'Start Date': ['2026-03-01', '2026-03-02']
        })
        mock_instance = mock_ticker_class.return_value
        mock_instance.insider_transactions = mock_df
        
        result = await tool.execute(symbol="US.TSLA")
        
        self.assertIn("近期高管内幕交易追踪", result)
        self.assertIn("Accumulation", result)
        self.assertIn("净买入/抄底", result)
        self.assertIn("Elon Musk", result)
        self.assertIn("买入", result)
        self.assertIn("500,000", result)
        self.assertIn("见底护盘信号", result)

    @patch("src.plugins.tools.research_tools.yf.Ticker")
    async def test_insider_trading_net_distribution_en(self, mock_ticker_class):
        """测试场景：高管疯狂套现，整体处于派发状态 (Distribution/英文)"""
        tool = InsiderTradingTool(language="en")
        
        mock_df = pd.DataFrame({
            'Shares': [-100000, -50000],
            'Value': [-15000000, -7500000],  # 负数代表抛售套现
            'Insider': ['Tim Cook', 'Luca Maestri'],
            'Start Date': ['2026-03-10', '2026-03-12']
        })
        mock_instance = mock_ticker_class.return_value
        mock_instance.insider_transactions = mock_df
        
        result = await tool.execute(symbol="AAPL")
        
        self.assertIn("Recent Insider Trading Tracking", result)
        self.assertIn("Distribution", result)
        self.assertIn("Net Selling", result)
        self.assertIn("Tim Cook", result)
        self.assertIn("SELL", result)

    @patch("src.plugins.tools.research_tools.yf.Ticker")
    async def test_insider_trading_404_error(self, mock_ticker_class):
        """测试场景：API 发生 404 报错 (数据源完全无收录)"""
        tool = InsiderTradingTool(language="zh")
        
        mock_instance = mock_ticker_class.return_value
        # 强制抛出包含 "404" 的异常
        type(mock_instance).insider_transactions = PropertyMock(side_effect=Exception("HTTP Error 404: Not Found"))
        
        result = await tool.execute(symbol="US.UNKNOWN")
        
        self.assertIn("[数据缺失]", result)
        self.assertIn("未找到 UNKNOWN", result)

if __name__ == '__main__':
    unittest.main()