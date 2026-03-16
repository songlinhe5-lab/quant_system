import logging
import asyncio
import yfinance as yf
import pandas as pd
from typing import Dict, Any
from src.core.agentic_tools import BaseTool

logger = logging.getLogger("MarketTools")

class MacroResonanceTool(BaseTool):
    @property
    def name(self) -> str: return "get_macro_resonance"
    
    @property
    def description(self) -> str: 
        return "获取跨市场共振指标，包括美元指数(DXY)、十年期美债收益率(US10Y)、黄金(GLD)和比特币(BTC)的最新异动状态，用于判断宏观流动性枯竭或风险偏好。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    async def execute(self, **kwargs) -> Any:
        symbols = {"DXY": "DX=F", "US10Y": "^TNX", "Gold": "GLD", "BTC": "BTC-USD"}
        results = {}
        try:
            def fetch():
                data = yf.download(list(symbols.values()), period="5d", interval="1d", progress=False)
                # 🌟 修复 2: 解决 MultiIndex 降维导致获取到 DataFrame 而非 Series 的致命 Bug
                # 直接提取 'Close' 面板，剥离 High/Low/Open/Volume 干扰维度
                if data is not None and isinstance(data.columns, pd.MultiIndex):
                    if 'Close' in data.columns:
                        return data['Close']
                    elif 'Adj Close' in data.columns:
                        return data['Adj Close']
                return data
            
            df = await asyncio.to_thread(fetch)
            for name, ticker in symbols.items():
                if df is not None and ticker in df.columns:
                    series = df[ticker].dropna()
                    if len(series) >= 2:
                        # 现在 series 绝对是一维数据，float 转换固若金汤
                        curr = float(series.iloc[-1])
                        prev = float(series.iloc[-2])
                        pct_change = (curr - prev) / prev * 100
                        results[name] = {"price": round(curr, 2), "change_pct": round(pct_change, 2)}
        except Exception as e:
            logger.error(f"MacroResonanceTool 崩溃: {e}")
            return {"error": str(e)}
        return results

class OptionsOddsTool(BaseTool):
    @property
    def name(self) -> str: return "get_options_odds"
    
    @property
    def description(self) -> str: 
        return "提取美股期权链数据，计算隐含波动率(IV)并反推华尔街真金白银押注的财报日/短期涨跌幅赔率。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "股票代码，例如 AAPL (不需要 US. 前缀)"}
            },
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        symbol = kwargs.get("symbol", "").replace("US.", "").replace("HK.", "")
        if not symbol: return {"error": "Missing symbol"}
        try:
            def fetch():
                tk = yf.Ticker(symbol)
                opts = tk.options
                if not opts: return {"error": f"未找到 {symbol} 的期权链"}
                nearest_date = opts[0]
                chain = tk.option_chain(nearest_date)
                avg_iv = (chain.calls['impliedVolatility'].mean() + chain.puts['impliedVolatility'].mean()) / 2
                return {
                    "symbol": symbol,
                    "nearest_expiration": nearest_date,
                    "implied_volatility_avg": round(avg_iv, 4),
                    "market_implied_move_pct": round(avg_iv * 100 / 19.1, 2) # 极简版日度隐含波动率折算
                }
            return await asyncio.to_thread(fetch)
        except Exception as e:
            return {"error": str(e)}

class WebSearchTool(BaseTool):
    @property
    def name(self) -> str: return "search_web_narrative"
    
    @property
    def description(self) -> str: 
        return "搜索全网新闻与论坛，获取当前市场的主线叙事(Narrative)和散户情绪。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}

    async def execute(self, **kwargs) -> Any:
        query = kwargs.get("query", "")
        # 暂时使用 Mock 返回，后续可接 DuckDuckGo API 或 Tavily
        logger.info(f"🌐 [WebSearch] 探员正在搜索: {query}")
        return f"Mocked Web Search Results for [{query}]: Market liquidity is tightening, rotating from Tech to Defensive Utilities. High institutional Call Sweeps detected."