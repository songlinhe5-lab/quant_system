import logging
import asyncio
import yfinance as yf
import pandas as pd
from typing import Dict, Any
from src.core.agentic_tools import BaseTool

logger = logging.getLogger("CrossAssetTools")

class MacroResonanceTool(BaseTool):
    @property
    def name(self) -> str: return "get_macro_resonance"
    
    @property
    def description(self) -> str: 
        return "提取当前美元指数(DXY)、美债收益率(US10Y)、黄金(GLD)和比特币(BTC)异动，用于判断宏观流动性。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    async def execute(self, **kwargs) -> Any:
        symbols = {"DXY": "DX-Y.NYB", "US10Y": "^TNX", "Gold": "GLD", "BTC": "BTC-USD"}
        results = {}
        try:
            def fetch():
                data = yf.download(list(symbols.values()), period="5d", interval="1d", progress=False)
                if data is not None and isinstance(data.columns, pd.MultiIndex):
                    data.columns = [c[1] if isinstance(c, tuple) else c for c in data.columns]
                return data
            
            df = await asyncio.to_thread(fetch)
            for name, ticker in symbols.items():
                if df is not None and ticker in df.columns:
                    series = df[ticker].dropna()
                    if len(series) >= 2:
                        curr, prev = float(series.iloc[-1]), float(series.iloc[-2])
                        pct_change = (curr - prev) / prev * 100
                        results[name] = {"price": round(curr, 2), "change_pct": round(pct_change, 2)}
        except Exception as e:
            return {"error": str(e)}
        return results