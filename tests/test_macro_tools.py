from typing import Optional

import pytest
import pandas as pd
from unittest.mock import MagicMock, patch, AsyncMock
import asyncio

from src.plugins.tools.macro_tools import MacroResonanceTool, EconomicCalendarTool

# ==========================================
# 辅助方法：生成 Mock 的 aiohttp Session 上下文
# ==========================================
def create_mock_aiohttp_session(status: int = 200, json_data: Optional[dict] = None):
    """伪造 aiohttp.ClientSession 及其上下文管理器"""
    mock_resp = AsyncMock()
    mock_resp.status = status
    mock_resp.json.return_value = json_data or {}

    mock_get_ctx = MagicMock()
    mock_get_ctx.__aenter__.return_value = mock_resp

    mock_session_instance = MagicMock()
    mock_session_instance.get.return_value = mock_get_ctx

    mock_session_ctx = MagicMock()
    mock_session_ctx.__aenter__.return_value = mock_session_instance

    return mock_session_ctx

# ==========================================
# 1. MacroResonanceTool 单元测试
# ==========================================
class TestMacroResonanceTool:
    
    @pytest.mark.asyncio
    async def test_macro_resonance_risk_off_zh(self):
        """测试场景：美元与美债收益率双双飙升，触发中文 RISK OFF 警报"""
        tool = MacroResonanceTool(language="zh")
        
        # 模拟 MultiIndex 结构的 DataFrame (两行数据代表昨天和今天)
        mock_data = pd.DataFrame({
            "DX=F": [100.0, 101.0],   # 美元走强 +1.00% (>0.5%)
            "^TNX": [4.00, 4.10],     # 美债飙升 +2.50% (>2.0%)
            "GLD": [200.0, 198.0],
            "BTC-USD": [60000, 58000]
        })
        
        with patch("yfinance.download") as mock_download:
            mock_result = MagicMock()
            mock_result.empty = False
            mock_result.columns = pd.MultiIndex.from_tuples([('Close', col) for col in mock_data.columns])
            mock_result.__getitem__.side_effect = lambda key: mock_data if key == 'Close' else mock_result
            mock_download.return_value = mock_result
            
            result = await tool.execute()
            
            # 验证解析是否成功，计算结果是否正确
            assert "DX=F" not in result # 应映射为可读的 DXY
            assert "DXY" in result
            assert "US10Y" in result
            assert "1.0%" in result
            assert "2.5%" in result
            
            # 验证风险预警逻辑是否触发
            assert "🚨 [风险预警]" in result
            assert "流动性承压" in result

    @pytest.mark.asyncio
    async def test_macro_resonance_risk_on_en(self):
        """测试场景：英文模式下，宏观压力减弱，触发 RISK ON 评估"""
        tool = MacroResonanceTool(language="en")
        
        mock_data = pd.DataFrame({
            "DX=F": [105.0, 104.0],   # 美元走弱
            "^TNX": [4.35, 4.20],     # 美债走弱
        })
        
        with patch("yfinance.download") as mock_download:
            mock_result = MagicMock()
            mock_result.empty = False
            mock_result.columns = pd.MultiIndex.from_tuples([('Close', col) for col in mock_data.columns])
            mock_result.__getitem__.side_effect = lambda key: mock_data if key == 'Close' else mock_result
            mock_download.return_value = mock_result
            
            result = await tool.execute()
            
            # 验证英文语境下的输出
            assert "[Environment Assessment]" in result
            assert "Macro pressure is easing" in result

    @pytest.mark.asyncio
    async def test_macro_resonance_empty_source(self):
        """测试场景：当 yfinance 抽风返回空数据时的降级兜底"""
        tool = MacroResonanceTool(language="zh")
        
        with patch("yfinance.download", return_value=None):
            result = await tool.execute()
            assert "暂时无法从数据源拉取宏观指标" in result

# ==========================================
# 2. EconomicCalendarTool 单元测试
# ==========================================
class TestEconomicCalendarTool:

    @pytest.mark.asyncio
    async def test_ec_no_api_key_fallback(self):
        """测试场景：未配置 API Key 时的模拟兜底逻辑"""
        tool = EconomicCalendarTool(finnhub_api_key="")
        result = await tool.execute()
        
        # 🌟 核心验证：系统诚实地告知宏观风险状态“未知”，并要求保持警惕
        assert "未知" in result
        assert "降级运行" in result
        assert "切勿假定宏观绝对安全" in result

    @pytest.mark.asyncio
    async def test_ec_real_api_with_high_impact_zh(self):
        """测试场景：真实 API 拦截到美国 High-Impact 事件，触发最高级别避险指令"""
        tool = EconomicCalendarTool(finnhub_api_key="valid_key", language="zh")
        
        mock_data = {
            "economicCalendar": [
                {"country": "US", "impact": "high", "time": "2026-03-20 18:00:00", "event": "FOMC Press Conference", "estimate": "5.25", "actual": "5.25"},
                {"country": "CN", "impact": "high", "time": "2026-03-20 02:00:00", "event": "GDP YoY", "estimate": "5.0", "actual": "5.0"}, # 非美国事件应被忽略
                {"country": "US", "impact": "low", "time": "2026-03-21 14:00:00", "event": "Minor Event"} # Low-impact 应被忽略
            ]
        }
        
        mock_session_ctx = create_mock_aiohttp_session(status=200, json_data=mock_data)
        
        with patch("aiohttp.ClientSession", return_value=mock_session_ctx):
            result = await tool.execute(lookahead_hours=48)
            
            # 验证只提取了美国的 High-Impact 事件
            assert "FOMC Press Conference" in result
            assert "GDP YoY" not in result
            assert "Minor Event" not in result
            
            # 验证警报输出
            assert "系统强制避险指令" in result
            assert "强烈建议【停止买入】(HOLD)" in result

    @pytest.mark.asyncio
    async def test_ec_real_api_safe_window_en(self):
        """测试场景：英文模式下，API 数据显示无核弹级事件，判断为安全窗口"""
        tool = EconomicCalendarTool(finnhub_api_key="valid_key", language="en")
        
        mock_data = {
            "economicCalendar": [
                {"country": "US", "impact": "low", "time": "2026-03-20 14:00:00", "event": "Minor Event"} 
            ]
        }
        
        mock_session_ctx = create_mock_aiohttp_session(status=200, json_data=mock_data)
        
        with patch("aiohttp.ClientSession", return_value=mock_session_ctx):
            result = await tool.execute(lookahead_hours=24)
            
            # 验证英文安全提示
            assert "No 'nuclear-level' macro data releases" in result
            assert "Safe Window" in result

    @pytest.mark.asyncio
    async def test_ec_api_error_handling(self):
        """测试场景：当 Finnhub API 返回 500 服务器错误或权限拒绝时，确保向上层抛出异常"""
        tool = EconomicCalendarTool(finnhub_api_key="invalid_key")
        
        mock_session_ctx = create_mock_aiohttp_session(status=401, json_data={})
        
        with patch("aiohttp.ClientSession", return_value=mock_session_ctx):
            # 工具的 execute 方法在碰到非 200 状态码时会主动抛出 Exception
            with pytest.raises(Exception) as exc_info:
                await tool.execute()
                
            assert "状态码: 401" in str(exc_info.value)