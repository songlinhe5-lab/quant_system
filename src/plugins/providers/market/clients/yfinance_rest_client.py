import logging
import asyncio
import yfinance as yf

logger = logging.getLogger("YFinanceClient")

class YFinanceRestClient:
    """YFinance 轮询客户端"""
    
    @staticmethod
    async def fetch_fast_info(symbol: str) -> dict:
        """利用线程池隔离同步 IO，获取最新行情快照"""
        try:
            clean_sym = symbol.split('.')[-1]
            ticker = await asyncio.to_thread(yf.Ticker, clean_sym)
            info = await asyncio.to_thread(lambda: ticker.fast_info)
            # 转换为普通字典返回
            return dict(info)
        except Exception as e:
            logger.debug(f"YFinance 获取 {symbol} 失败: {e}")
            return {}