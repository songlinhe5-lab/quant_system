import logging
import asyncio
import yfinance as yf
import akshare as ak
import pandas as pd

logger = logging.getLogger("HKRestClients")

class AKShareHKClient:
    @staticmethod
    async def fetch_spot_em() -> pd.DataFrame:
        """异步拉取东方财富全市场快照"""
        try:
            return await asyncio.to_thread(ak.stock_hk_spot_em)
        except Exception as e:
            logger.error(f"AKShare 拉取失败: {e}")
            return pd.DataFrame()

class YFinanceHKClient:
    @staticmethod
    async def fetch_history(symbol: str) -> pd.DataFrame:
        """异步拉取雅虎行情"""
        try:
            # 符号转换：HK.00700 -> 0700.HK
            yf_symbol = symbol.replace("HK.", "")[1:] + ".HK" 
            ticker = yf.Ticker(yf_symbol)
            return await asyncio.to_thread(lambda: ticker.history(period="1d"))
        except Exception as e:
            logger.debug(f"yfinance 拉取失败 [{symbol}]: {e}")
            return pd.DataFrame()