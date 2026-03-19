import logging
import asyncio
import yfinance as yf
import pandas as pd
from typing import Dict, Any

from src.core.agentic_tools import BaseTool

logger = logging.getLogger("NarrativeTools")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # WebSearchTool
        "ws_desc": "接入搜索引擎抓取最新市场新闻与 Reddit/X 情绪叙事。当标的出现无端波动或需要确认全网热点时使用。",
        "ws_param_query": "搜索关键词",
        "ws_err_no_query": "⚠️ 请输入搜索关键词。",
        "ws_err_no_res": "⚪ 未能搜到相关叙事新闻。",
        "ws_err_import": "⚠️ 系统未安装 duckduckgo_search，无法执行全网搜索。",
        "ws_report_title": "【全网叙事搜索结果 - {query}】\n",
        "ws_err_fail": "搜索失败: {error}",

        # SectorHeatmapTool
        "sh_desc": "获取当日美股各大板块 ETF 的涨跌排行，判断资金是在流入防御性板块还是进攻性板块，识别 RISK ON/OFF 情绪。",
        "sh_err_no_data": "⚪ 暂无板块热力数据。",
        "sh_risk_off": "RISK OFF (防守模式，资金流向避险)",
        "sh_risk_on": "RISK ON (进攻模式，资金追逐利润)",
        "sh_report_title": "【全球板块资金流向热力图】\n- 当前偏好: {regime}\n- 各板块表现: ",
        "sh_err_fail": "获取热力图失败: {error}"
    },
    "en": {
        # WebSearchTool
        "ws_desc": "Access search engines to scrape the latest market news and Reddit/X sentiment narratives. Use when a stock exhibits unexplained volatility or to confirm trending web topics.",
        "ws_param_query": "Search query keyword",
        "ws_err_no_query": "⚠️ Please provide a search query.",
        "ws_err_no_res": "⚪ No relevant narrative news found.",
        "ws_err_import": "⚠️ duckduckgo_search is not installed; web search cannot be executed.",
        "ws_report_title": "[Web Narrative Search Results - {query}]\n",
        "ws_err_fail": "Search failed: {error}",

        # SectorHeatmapTool
        "sh_desc": "Get daily performance rankings of major US sector ETFs to determine if capital is flowing into defensive or offensive sectors, identifying RISK ON/OFF sentiment.",
        "sh_err_no_data": "⚪ No sector heatmap data available.",
        "sh_risk_off": "RISK OFF (Defensive Mode, Capital flowing to safe havens)",
        "sh_risk_on": "RISK ON (Offensive Mode, Capital chasing yields)",
        "sh_report_title": "[Global Sector Capital Flow Heatmap]\n- Current Preference: {regime}\n- Sector Performance: ",
        "sh_err_fail": "Failed to fetch sector heatmap: {error}"
    }
}

# ==========================================
# 🌐 全网叙事搜索工具
# ==========================================
class WebSearchTool(BaseTool):
    """
    🌐 全网叙事搜索工具
    接入 DuckDuckGo 抓取最新的市场新闻与社交媒体情绪。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: 
        return "search_web_narrative"
    
    @property
    def description(self) -> str: 
        return self.t["ws_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object", 
            "properties": {
                "query": {"type": "string", "description": self.t["ws_param_query"]}
            }, 
            "required": ["query"]
        }

    async def execute(self, **kwargs) -> Any:
        query = kwargs.get("query", "")
        if not query:
            return self.t["ws_err_no_query"]
            
        try:
            from duckduckgo_search import DDGS
            def search():
                with DDGS() as ddgs:
                    # 抓取前 3 条最新新闻
                    results = [r for r in ddgs.news(query, max_results=3)]
                    return results
            
            news_items = await asyncio.to_thread(search)
            if not news_items: 
                return self.t["ws_err_no_res"]
            
            summary = "\n".join([f"- {item['title']}: {item['body']}" for item in news_items])
            report = self.t["ws_report_title"].format(query=query) + summary
            return report
            
        except ImportError:
            return self.t["ws_err_import"]
        except Exception as e:
            logger.error(f"WebSearchTool 执行异常: {e}")
            return self.t["ws_err_fail"].format(error=str(e))


# ==========================================
# 🔥 板块热力图工具
# ==========================================
class SectorHeatmapTool(BaseTool):
    """
    🔥 板块热力图工具
    通过 SPDR 行业 ETF 判断全市场资金的进攻与防御偏好。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: 
        return "get_sector_heatmap"
    
    @property
    def description(self) -> str: 
        return self.t["sh_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    async def execute(self, **kwargs) -> Any:
        # 使用 SPDR 的行业 ETF 作为板块资金流向的代理，双语适配
        sectors = {
            "XLK": {"zh": "科技 (Tech)", "en": "Technology (XLK)"},
            "XLF": {"zh": "金融 (Financials)", "en": "Financials (XLF)"},
            "XLV": {"zh": "医疗 (Healthcare)", "en": "Healthcare (XLV)"},
            "XLE": {"zh": "能源 (Energy)", "en": "Energy (XLE)"},
            "XLU": {"zh": "公用事业 (Utilities - 防御)", "en": "Utilities (XLU - Defensive)"},
            "XLP": {"zh": "消费品 (Staples - 防御)", "en": "Consumer Staples (XLP - Defensive)"}
        }
        try:
            def fetch():
                data = yf.download(list(sectors.keys()), period="2d", interval="1d", progress=False)
                if data is None or data.empty:
                    return None
                
                # 🌟 修复：精准处理 yfinance 批量下载的 MultiIndex 返回结构
                if isinstance(data.columns, pd.MultiIndex):
                    if 'Close' in data.columns:
                        closes = data['Close']
                    elif 'Adj Close' in data.columns:
                        closes = data['Adj Close']
                    else:
                        closes = data
                else:
                    closes = data
                
                ranking = {}
                for ticker, names in sectors.items():
                    if ticker in closes.columns:
                        series = closes[ticker].dropna()
                        if len(series) >= 2:
                            pct = (series.iloc[-1] - series.iloc[-2]) / series.iloc[-2] * 100
                            name = names.get(self.language, names["zh"])
                            ranking[name] = round(float(pct), 2)
                
                # 按涨跌幅降序排序
                return dict(sorted(ranking.items(), key=lambda item: item[1], reverse=True))
            
            heatmap = await asyncio.to_thread(fetch)
            if not heatmap:
                return self.t["sh_err_no_data"]
            
            # AI 逻辑判断辅助
            is_risk_off = False
            top_sectors = list(heatmap.keys())[:2]
            
            # 检测领涨板块中是否包含防御性关键词
            defensive_keywords = ["防御", "Defensive", "Utilities", "Staples", "公用事业", "消费品"]
            for sector in top_sectors:
                if any(kw in sector for kw in defensive_keywords):
                    is_risk_off = True
                    break
                
            regime_str = self.t["sh_risk_off"] if is_risk_off else self.t["sh_risk_on"]
            
            # 格式化组装为大模型容易阅读的战报
            heatmap_str = ", ".join([f"{k}({v:+.2f}%)" for k, v in heatmap.items()])
            report = self.t["sh_report_title"].format(regime=regime_str) + heatmap_str
            
            return report
            
        except Exception as e:
            logger.error(f"SectorHeatmapTool 执行异常: {e}", exc_info=True)
            return self.t["sh_err_fail"].format(error=str(e))