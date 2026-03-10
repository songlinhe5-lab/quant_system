import asyncio
import logging
import akshare as ak
import pandas as pd

logger = logging.getLogger("AkShareUSClient")

class AkShareUSClient:
    """专职美股实时行情快照"""

    @staticmethod
    async def fetch_us_spot() -> pd.DataFrame:
        """异步拉取美股全市场快照"""
        try:
            # 这个接口一次性返回全市场美股报价，比逐个查新闻快得多
            df = await asyncio.to_thread(ak.stock_us_spot_em)
            return df
        except Exception as e:
            logger.error(f"AkShare 美股行情快照获取失败: {e}")
            return pd.DataFrame()