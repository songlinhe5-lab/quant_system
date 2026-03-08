import asyncio
import time
import logging
import akshare as ak
import pandas as pd

logger = logging.getLogger("AKShareClient")

class AKShareClient:
    """纯网络 I/O：只负责调 API，并处理同步转异步和异常捕获"""
    
    def _fetch_em_sync(self, symbol: str) -> pd.DataFrame:
        """这是同步阻塞的底层方法，不要直接在 async 里调！"""
        try:
            # 💡 注意：东方财富通常需要 6 位数字代码，如腾讯 00700.HK -> 00700
            clean_symbol = symbol.split('.')[-1] if '.' in symbol else symbol
            return ak.stock_news_em(symbol=clean_symbol)
        except Exception as e:
            logger.error(f"AKShare 接口调用失败 ({symbol}): {e}")
            return pd.DataFrame()

    async def fetch_stock_news_async(self, symbol: str) -> pd.DataFrame:
        """
        🚨 极其关键的架构设计：将同步的爬虫操作扔进线程池，
        绝对保卫主循环 (Event Loop) 不被 HTTP 等待卡死！
        """
        return await asyncio.to_thread(self._fetch_em_sync, symbol)