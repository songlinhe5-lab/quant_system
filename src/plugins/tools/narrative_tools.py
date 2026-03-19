import logging
import asyncio
import yfinance as yf
from typing import Dict, Any
from src.core.agentic_tools import BaseTool

logger = logging.getLogger("NarrativeTools")

class WebSearchTool(BaseTool):
    @property
    def name(self) -> str: return "search_web_narrative"
    
    @property
    def description(self) -> str: 
        return "接入搜索引擎抓取最新市场新闻与 Reddit/X 情绪叙事。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}

    async def execute(self, **kwargs) -> Any:
        query = kwargs.get("query", "")
        try:
            from duckduckgo_search import DDGS
            def search():
                with DDGS() as ddgs:
                    # 抓取前 3 条最新新闻
                    results = [r for r in ddgs.news(query, max_results=3)]
                    return results
            
            news_items = await asyncio.to_thread(search)
            if not news_items: return "未能搜到相关叙事新闻。"
            
            summary = "\n".join([f"- {item['title']}: {item['body']}" for item in news_items])
            return summary
        except ImportError:
            return "系统未安装 duckduckgo_search，无法执行全网搜索。"
        except Exception as e:
            return {"error": str(e)}

class SectorHeatmapTool(BaseTool):
    @property
    def name(self) -> str: return "get_sector_heatmap"
    
    @property
    def description(self) -> str: 
        return "获取当日美股各大板块 ETF 的涨跌排行，判断资金是在流入防御性板块(公用事业)还是进攻性板块(科技)。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    async def execute(self, **kwargs) -> Any:
        # 使用 SPDR 的行业 ETF 作为板块资金流向的代理
        sectors = {
            "XLK": "科技 (Tech)",
            "XLF": "金融 (Financials)",
            "XLV": "医疗 (Healthcare)",
            "XLE": "能源 (Energy)",
            "XLU": "公用事业 (Utilities - 防御)",
            "XLP": "消费品 (Staples - 防御)"
        }
        try:
            def fetch():
                data = yf.download(list(sectors.keys()), period="2d", interval="1d", progress=False)
                closes = data['Close'] if data is not None and 'Close' in data else data
                
                ranking = {}
                for ticker, name in sectors.items():
                    if closes is not None and ticker in closes.columns:
                        series = closes[ticker].dropna()
                        if len(series) >= 2:
                            pct = (series.iloc[-1] - series.iloc[-2]) / series.iloc[-2] * 100
                            ranking[name] = round(float(pct), 2)
                
                # 按涨跌幅排序
                sorted_ranking = dict(sorted(ranking.items(), key=lambda item: item[1], reverse=True))
                return sorted_ranking
            
            heatmap = await asyncio.to_thread(fetch)
            
            # AI 逻辑判断辅助
            is_risk_off = False
            top_sectors = list(heatmap.keys())[:2]
            if any("防御" in s for s in top_sectors):
                is_risk_off = True
                
            return {
                "sector_performance_pct": heatmap,
                "market_regime": "RISK OFF (防守模式，资金流向避险)" if is_risk_off else "RISK ON (进攻模式，资金追逐利润)"
            }
        except Exception as e:
            return {"error": str(e)}