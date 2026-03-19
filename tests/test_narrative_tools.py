import unittest
from unittest.mock import MagicMock, patch
import pandas as pd
import asyncio

# 假设您的代码在 src/plugins/tools/narrative_tools.py
from src.plugins.tools.narrative_tools import (
    WebSearchTool,
    SectorHeatmapTool
)

class TestNarrativeTools(unittest.IsolatedAsyncioTestCase):
    """
    📰 叙事感知工具箱 (Narrative Tools) 单元测试
    覆盖：全网叙事搜索 (DuckDuckGo)、板块热力图风险偏好探测 (YFinance)。
    """

    # ==========================================
    # 🌐 全网叙事搜索工具测试
    # ==========================================
    @patch("duckduckgo_search.DDGS")
    async def test_web_search_success_zh(self, mock_ddgs_class):
        """测试场景：成功搜索到相关新闻叙事 (中文)"""
        tool = WebSearchTool(language="zh")
        
        # 伪造搜索结果上下文管理器
        mock_instance = mock_ddgs_class.return_value.__enter__.return_value
        mock_instance.news.return_value = [
            {"title": "英伟达发布新一代 AI 芯片", "body": "股价盘后大涨 5%..."},
            {"title": "科技巨头财报超预期", "body": "带动纳指再创新高..."}
        ]
        
        result = await tool.execute(query="NVDA")
        
        self.assertIn("全网叙事搜索结果", result)
        self.assertIn("英伟达发布新一代 AI 芯片", result)
        self.assertIn("股价盘后大涨 5%", result)

    @patch("duckduckgo_search.DDGS")
    async def test_web_search_no_results_en(self, mock_ddgs_class):
        """测试场景：未搜索到相关新闻 (英文)"""
        tool = WebSearchTool(language="en")
        
        mock_instance = mock_ddgs_class.return_value.__enter__.return_value
        mock_instance.news.return_value = []
        
        result = await tool.execute(query="SOME_UNKNOWN_TICKER")
        
        self.assertIn("No relevant narrative news found", result)

    async def test_web_search_no_query(self):
        """测试场景：防范未提供搜索关键词的空跑"""
        tool = WebSearchTool(language="zh")
        result = await tool.execute(query="")
        self.assertIn("请输入搜索关键词", result)

    # ==========================================
    # 🔥 板块热力图工具测试
    # ==========================================
    @patch("src.plugins.tools.narrative_tools.yf.download")
    async def test_sector_heatmap_risk_on_zh(self, mock_download):
        """测试场景：科技与金融领涨，判定为 RISK ON (进攻模式/中文)"""
        tool = SectorHeatmapTool(language="zh")
        
        # 伪造 2 天的收盘价，XLK(科技) 和 XLF(金融) 涨幅最大
        mock_df = pd.DataFrame({
            "XLK": [100.0, 105.0],  # +5% (科技/进攻)
            "XLF": [100.0, 102.0],  # +2% (金融/进攻)
            "XLU": [100.0, 99.0],   # -1% (公用事业/防御)
            "XLP": [100.0, 100.0]   # +0% (消费品/防御)
        })
        mock_download.return_value = mock_df
        
        result = await tool.execute()
        
        self.assertIn("全球板块资金流向热力图", result)
        self.assertIn("RISK ON", result)
        self.assertIn("进攻模式", result)
        self.assertIn("科技 (Tech)(+5.00%)", result)
        self.assertIn("金融 (Financials)(+2.00%)", result)

    @patch("src.plugins.tools.narrative_tools.yf.download")
    async def test_sector_heatmap_risk_off_en(self, mock_download):
        """测试场景：公用事业和消费品领涨，判定为 RISK OFF (防守模式/英文)"""
        tool = SectorHeatmapTool(language="en")
        
        # 伪造 2 天的收盘价，XLU(公用事业) 和 XLP(消费品) 涨幅最大
        mock_df = pd.DataFrame({
            "XLK": [100.0, 95.0],   # -5% (科技/进攻)
            "XLF": [100.0, 98.0],   # -2% (金融/进攻)
            "XLU": [100.0, 103.0],  # +3% (公用事业/防御)
            "XLP": [100.0, 101.5]   # +1.5% (消费品/防御)
        })
        mock_download.return_value = mock_df
        
        result = await tool.execute()
        
        self.assertIn("Global Sector Capital Flow Heatmap", result)
        self.assertIn("RISK OFF", result)
        self.assertIn("Defensive Mode", result)
        self.assertIn("Utilities (XLU - Defensive)(+3.00%)", result)
        self.assertIn("Consumer Staples (XLP - Defensive)(+1.50%)", result)

    @patch("src.plugins.tools.narrative_tools.yf.download")
    async def test_sector_heatmap_no_data(self, mock_download):
        """测试场景：雅虎财经 API 未返回数据时的优雅降级"""
        tool = SectorHeatmapTool(language="zh")
        
        # 模拟外部数据源抽风
        mock_download.return_value = pd.DataFrame()
        
        result = await tool.execute()
        
        self.assertIn("暂无板块热力数据", result)

if __name__ == '__main__':
    unittest.main()