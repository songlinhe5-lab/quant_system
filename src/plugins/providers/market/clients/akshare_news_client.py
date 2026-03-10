import asyncio
import logging
import akshare as ak
import pandas as pd

logger = logging.getLogger("AKShareNewsClient")

class AKShareNewsClient:
    """专职新闻/舆情抓取：只负责调 API"""
    
    @staticmethod
    async def fetch_stock_news(symbol: str) -> pd.DataFrame:
        """异步拉取东方财富新闻快照"""
        # 💡 逻辑保持：HK.00700 -> 00700, US.AAPL -> AAPL
        clean_symbol = symbol.split('.')[-1]
        
        try:
            # 丢进线程池，防止爬虫阻塞主引擎
            df = await asyncio.to_thread(ak.stock_news_em, symbol=clean_symbol)
            return df
        except Exception as e:
            logger.debug(f"AKShare 新闻接口调用失败 ({symbol}): {e}")
            return pd.DataFrame()