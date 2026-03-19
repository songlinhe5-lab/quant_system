import pytest
import pandas as pd
from unittest.mock import MagicMock, patch
import asyncio
from src.plugins.tools.macro_tools import MacroResonanceTool

@pytest.mark.asyncio
async def test_macro_resonance_analysis():
    """验证宏观共振工具的 MultiIndex 处理与逻辑诊断能力"""
    tool = MacroResonanceTool()
    
    # 模拟 MultiIndex 结构的 DataFrame
    # 模拟两行五列数据（昨日与今日）
    mock_data = pd.DataFrame({
        "DX=F": [104.0, 105.0],   # 美元走强 +0.96%
        "^TNX": [4.20, 4.35],    # 美债收益率飙升 +3.57%
        "GLD": [200.0, 198.0],   # 黄金跌
        "BTC-USD": [60000, 58000] # 比特币跌
    })
    
    with patch("yfinance.download") as mock_download:
        # 构造复杂的 yf.download 返回对象
        mock_result = MagicMock()
        mock_result.empty = False
        mock_result.columns = pd.MultiIndex.from_tuples([('Close', col) for col in mock_data.columns])
        # 拦截 __getitem__ 以返回正确的 Close 面板
        mock_result.__getitem__.side_effect = lambda key: mock_data if key == 'Close' else mock_result
        
        mock_download.return_value = mock_result
        
        result = await tool.execute()
        
        # 1. 验证解析是否成功
        assert "DXY" in result
        assert "US10Y" in result
        
        # 2. 验证变化率计算是否准确
        assert "+0.96%" in result # DXY
        assert "+3.57%" in result # US10Y
        
        # 3. 验证风险预警逻辑是否触发
        assert "🚨 [风险预警]" in result
        assert "流动性承压" in result

@pytest.mark.asyncio
async def test_macro_resonance_empty_source():
    """验证当 yfinance 抽风返回空数据时的兜底"""
    tool = MacroResonanceTool()
    
    with patch("yfinance.download", return_value=None):
        result = await tool.execute()
        assert "暂时无法" in result