import pytest
import pandas as pd
import numpy as np
from unittest.mock import MagicMock, patch
import asyncio

from src.plugins.tools.smart_money_tools import OptionsOddsTool

class TestOptionsOddsTool:
    """
    🎲 期权赔率工具 (OptionsOddsTool) 单元测试
    覆盖多语言输出、IV 计算逻辑以及各类边界降级场景。
    """
    
    @pytest.mark.asyncio
    async def test_options_odds_bullish_high_vol_zh(self):
        """测试场景：中文模式下，Call IV > Put IV 且日均波动率 > 5% (剧烈波动)"""
        tool = OptionsOddsTool(language="zh")
        
        with patch("yfinance.Ticker") as mock_ticker:
            instance = mock_ticker.return_value
            instance.options = ["2026-03-20"]
            
            mock_chain = MagicMock()
            # Call IV 平均 0.9，Put IV 平均 0.7 -> 平均 0.8 -> 日均波动约 5.04% (>5%)
            mock_chain.calls = pd.DataFrame({'impliedVolatility': [0.9, 0.9]})
            mock_chain.puts = pd.DataFrame({'impliedVolatility': [0.7, 0.7]})
            instance.option_chain.return_value = mock_chain
            
            result = await tool.execute(symbol="US.NVDA")
            
            # 验证多空偏见与数值计算
            assert "看涨偏见" in result
            assert "80.00%" in result   # 平均 IV 验证
            assert "5.04%" in result    # 市场预期单日波动幅验证
            
            # 验证剧烈波动的策略建议
            assert "剧烈波动预期" in result

    @pytest.mark.asyncio
    async def test_options_odds_bearish_low_vol_en(self):
        """测试场景：英文模式下，Put IV > Call IV 且日均波动率 <= 5% (情绪平稳)"""
        tool = OptionsOddsTool(language="en")
        
        with patch("yfinance.Ticker") as mock_ticker:
            instance = mock_ticker.return_value
            instance.options = ["2026-03-27"]
            
            mock_chain = MagicMock()
            # Call IV 平均 0.2，Put IV 平均 0.4 -> 平均 0.3 -> 日均波动约 1.89% (<=5%)
            mock_chain.calls = pd.DataFrame({'impliedVolatility': [0.2, 0.2]})
            mock_chain.puts = pd.DataFrame({'impliedVolatility': [0.4, 0.4]})
            instance.option_chain.return_value = mock_chain
            
            result = await tool.execute(symbol="US.AAPL")
            
            # 验证英文语境的多空偏见与数值计算
            assert "Bearish Bias" in result
            assert "30.00%" in result
            assert "1.89%" in result
            
            # 验证平稳波动的策略建议
            assert "stable market sentiment" in result

    @pytest.mark.asyncio
    async def test_options_odds_no_symbol(self):
        """测试场景：未提供有效的股票代码"""
        tool = OptionsOddsTool(language="zh")
        result = await tool.execute(symbol="")
        assert "缺少有效的股票代码" in result

    @pytest.mark.asyncio
    async def test_options_odds_no_options_chain(self):
        """测试场景：标的不支持期权交易，options 列表为空"""
        tool = OptionsOddsTool(language="zh")
        
        with patch("yfinance.Ticker") as mock_ticker:
            instance = mock_ticker.return_value
            instance.options = []  # 模拟没有期权链数据
            
            result = await tool.execute(symbol="HK.00700")
            
            assert "未能找到 0700.HK 的期权链数据" in result
            assert "不支持期权交易" in result

    @pytest.mark.asyncio
    async def test_options_odds_incomplete_data(self):
        """测试场景：期权链中 impliedVolatility 为空 (NaN)，防范计算崩溃"""
        tool = OptionsOddsTool(language="zh")
        
        with patch("yfinance.Ticker") as mock_ticker:
            instance = mock_ticker.return_value
            instance.options = ["2026-04-15"]
            
            mock_chain = MagicMock()
            # 模拟 Call 数据全为 NaN
            mock_chain.calls = pd.DataFrame({'impliedVolatility': [np.nan, np.nan]})
            mock_chain.puts = pd.DataFrame({'impliedVolatility': [0.3, 0.4]})
            instance.option_chain.return_value = mock_chain
            
            result = await tool.execute(symbol="US.TSLA")
            
            assert "期权链数据残缺" in result
            assert "无法计算有效 IV" in result