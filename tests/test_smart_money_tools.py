import pytest
from unittest.mock import MagicMock, patch
import asyncio
from src.plugins.tools.smart_money_tools import OptionsOddsTool

@pytest.mark.asyncio
async def test_options_odds_bullish_bias():
    """测试期权工具在看涨偏见下的输出"""
    tool = OptionsOddsTool()
    
    with patch("yfinance.Ticker") as mock_ticker:
        # 模拟 Ticker 对象
        instance = mock_ticker.return_value
        instance.options = ["2026-03-20", "2026-03-27"]
        
        # 模拟 option_chain 返回的数据
        mock_chain = MagicMock()
        # 模拟 Call IV 更高 (看涨)
        mock_chain.calls = {'impliedVolatility': MagicMock(dropna=lambda: MagicMock(mean=lambda: 0.50))}
        mock_chain.puts = {'impliedVolatility': MagicMock(dropna=lambda: MagicMock(mean=lambda: 0.30))}
        
        instance.option_chain.return_value = mock_chain
        
        result = await tool.execute(symbol="US.AAPL")
        
        assert "Bullish Bias" in result
        assert "50.00%" in result # (0.5+0.3)/2 = 0.4 = 40.0% -> wait, IV formatted as .2%
        # 0.4 / 15.87 * 100 = 2.52%
        assert "2.52%" in result

@pytest.mark.asyncio
async def test_options_odds_no_data():
    """测试无期权链时的兜底"""
    tool = OptionsOddsTool()
    
    with patch("yfinance.Ticker") as mock_ticker:
        instance = mock_ticker.return_value
        instance.options = [] # 模拟没有期权
        
        result = await tool.execute(symbol="HK.00700")
        assert "未能找到" in result
        assert "不支持期权交易" in result