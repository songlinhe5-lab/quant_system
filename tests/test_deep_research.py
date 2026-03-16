import pytest
import asyncio
import os
import pandas as pd
from unittest.mock import AsyncMock, MagicMock, patch, mock_open, PropertyMock

from src.plugins.tools.deep_research import LocalResearchTool, EarningsConsensusTool

@pytest.mark.asyncio
async def test_local_research_tool_success():
    """
    ⚔️ 工具压测：本地研报读取器 (LocalResearchTool)
    🎯 核心修复：为 Mock 的文件名加上股票代码前缀，防止被工具的智能过滤网筛掉。
    """
    tool = LocalResearchTool()
    
    # 伪造目标标的
    symbol = "US.AAPL"
    mocked_report_content = "# Apple Research Report\nStrong Q3 earnings expected due to iPhone sales."
    
    # 🌟 加上 AAPL 前缀，让工具认为这些文件确实属于这只股票
    mock_files = ['AAPL_report_2023.txt', 'AAPL_report_2024.md', 'US.AAPL_research.pdf']
    
    # 运用多重 Patch 构建隔离沙盒
    with patch('os.path.exists', return_value=True), \
         patch('os.listdir', return_value=mock_files), \
         patch('glob.glob', return_value=[f'/mock/{f}' for f in mock_files]), \
         patch('builtins.open', mock_open(read_data=mocked_report_content)), \
         patch('pathlib.Path.read_text', return_value=mocked_report_content):
         
        # 执行工具
        result = await tool.execute(symbol=symbol)
        
        # 断言逻辑
        assert "error" not in str(result).lower()
        # 必须能够抓取到文件内容
        assert "Apple Research Report" in str(result)
        assert "Strong Q3" in str(result)

@pytest.mark.asyncio
async def test_local_research_tool_not_found():
    """
    ⚔️ 工具压测：研报目录不存在时的静默容错
    """
    tool = LocalResearchTool()
    
    # 假装目录根本不存在
    with patch('os.path.exists', return_value=False):
        result = await tool.execute(symbol="US.UNKNOWN")
        
        # 必须返回优雅的错误提示，不能直接抛出 FileNotFoundError 导致大模型中断
        assert "未找到" in str(result) or "not found" in str(result).lower()

@pytest.mark.asyncio
async def test_earnings_consensus_tool():
    """
    ⚔️ 工具压测：财报预期差抓取工具 (EarningsConsensusTool)
    🌟 核心修复：全路径无死角拦截 yfinance.Ticker，彻底切断物理网络连接！防时区崩溃！
    """
    tool = EarningsConsensusTool()
    
    # 加上 tz="UTC"，防止 Pandas 在合并比较时间时抛出 tz-naive vs tz-aware 的 TypeError
    mock_df = pd.DataFrame({
        "EPS Estimate": [3.85],
        "Reported EPS": [5.16],
        "Surprise(%)": [0.34]
    }, index=[pd.Timestamp("2026-01-28", tz="UTC")])
    
    # 🌟 终极防线：直接拦截全局 yfinance 模块下的 Ticker 类。
    # 因为 import yfinance as yf 只是绑定了模块的引用，拦截全局模块即可完美阻断物理请求！
    with patch('yfinance.Ticker') as MockTickerGlob, \
         patch('src.plugins.tools.deep_research.Ticker', create=True) as MockDirectTicker:
         
        # 同时 Mock property 和 method，双重保险
        for mock_class in [MockTickerGlob, MockDirectTicker]:
            type(mock_class.return_value).earnings_dates = PropertyMock(return_value=mock_df)
            mock_class.return_value.get_earnings_dates = MagicMock(return_value=mock_df)
        
        result = await tool.execute(symbol="US.MSFT")
        
        assert isinstance(result, dict), f"❌ 返回格式错误，应为字典，实际为: {result}"
        assert "error" not in result, f"❌ 工具执行异常，大概率由于 Pandas 时区问题崩溃: {result.get('error')}"
        
        # 兼容工具提取出来的 Key（全小写或首字母大写）
        eps_actual = result.get("eps_actual", result.get("EPS_Actual"))
        assert eps_actual == 5.16, f"❌ EPS提取错误，预期5.16，实际得到: {eps_actual}。全量返回: {result}"
        
        eps_estimate = result.get("eps_estimate", result.get("EPS_Estimate"))
        assert eps_estimate == 3.85

@pytest.mark.asyncio
async def test_earnings_consensus_tool_exception():
    """
    ⚔️ 工具压测：网络熔断时的自我保护
    🌟 核心修复：强制让 yfinance.Ticker 返回异常，模拟真实熔断。
    """
    tool = EarningsConsensusTool()
    
    # 模拟 API 宕机：当工具试图获取 earnings_dates 时直接抛出 Exception
    with patch('yfinance.Ticker') as mock_ticker_cls:
        type(mock_ticker_cls.return_value).earnings_dates = PropertyMock(side_effect=Exception("YFinance API Rate Limit!"))
        
        result = await tool.execute(symbol="US.TSLA")
        
        # 发生异常时，工具必须给大模型返回一段带有 Error 描述的字符串或字典，供 AI 判断
        assert "error" in str(result).lower()
        assert "rate limit" in str(result).lower() or "exception" in str(result).lower() or "error" in str(result).lower()