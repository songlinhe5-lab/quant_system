import asyncio
import logging
import akshare as ak
import pandas as pd

logger = logging.getLogger("AKShareNewsClient")

class AKShareNewsClient:
    """专职新闻抓取：调用东方财富个股新闻接口"""
    @staticmethod
    async def fetch_stock_news(symbol: str) -> pd.DataFrame:
        # 提取纯数字代码，如 HK.00700 -> 00700, US.AAPL -> AAPL
        clean_symbol = symbol.split('.')[-1]
        
        def _fetch():
            return ak.stock_news_em(symbol=clean_symbol)
            
        return await asyncio.to_thread(_fetch)