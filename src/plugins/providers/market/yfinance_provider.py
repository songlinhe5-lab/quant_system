import logging
import asyncio
import pandas as pd
import yfinance as yf
from typing import List, Dict, Any, cast

# 🌟 强行继承刚刚写好的契约
from src.core.context import SystemContext
from src.core.event_bus import EventBus

logger = logging.getLogger("YFinanceProvider")

class YFinanceProvider:
    """
    雅虎财经历史数据穿梭机。
    特点：免费、无需 Token、支持美股/加密货币/部分港A股。
    架构防护：使用 asyncio.to_thread 彻底隔离 yfinance 的同步阻塞。
    """
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context

    async def startup(self) -> None:
        logger.info("🟢 YFinanceProvider 已挂载，准备好从雅虎白嫖历史 K 线。")

    async def shutdown(self) -> None:
        logger.info("🛑 YFinanceProvider 已下线。")

    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:
        logger.info(f"⏳ [YFinance] 正在向雅虎请求 {symbol} 的 {limit} 根 {timeframe} K线...")

        # 1. 将系统的 Timeframe 翻译成 YFinance 的周期
        # yfinance 支持: 1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo, 3mo
        tf_map = {
            "1M": "1m", "5M": "5m", "15M": "15m",
            "30M": "30m", "60M": "60m", "1D": "1d"
        }
        yf_interval = tf_map.get(timeframe.upper(), "1d")

        # 雅虎 API 的股票代码需要转换 (例如富途的 HK.00700 -> 0700.HK)
        yf_symbol = self._format_symbol(symbol)

        try:
            # 🌟 架构防护：将第三方同步 I/O 强制推入后台线程，保卫事件循环！
            data: pd.DataFrame = await asyncio.to_thread(self._sync_fetch, yf_symbol, yf_interval, limit)

            if data is None or data.empty:
                logger.warning(f"⚠️ [YFinance] {symbol} 拉取为空，可能是雅虎 API 抽风或标的错误。")
                return []

            # 2. 数据清洗与降维
            # yfinance 返回的 index 是 DatetimeIndex
            data.reset_index(inplace=True)
            
            # 提取时间列 (可能是 'Datetime' 或 'Date')
            time_col = 'Datetime' if 'Datetime' in data.columns else 'Date'
            
            # 格式化为与系统 StockEntity 完全一致的字符串 ("YYYY-MM-DD HH:MM:SS")
            data['timestamp'] = data[time_col].dt.strftime('%Y-%m-%d %H:%M:%S')

            # 重命名雅虎默认的大写列名为系统标准小写
            rename_map = {
                'Open': 'open_price', 'High': 'high_price', 
                'Low': 'low_price', 'Close': 'close_price', 'Volume': 'volume'
            }
            data.rename(columns=rename_map, inplace=True)

            # 裁切出我们需要的列并降维为 List[Dict]
            clean_df = data[['timestamp', 'open_price', 'high_price', 'low_price', 'close_price', 'volume']]
            records = clean_df.to_dict('records')
            
            logger.info(f"✅ [YFinance] 成功捞取 {symbol} 历史残卷 ({len(records)} 根)。")
            return cast(List[Dict[str, Any]], records)

        except Exception as e:
            logger.error(f"❌ [YFinance] 拉取 {symbol} 历史数据时发生异常: {e}")
            return []

    async def fetch_fundamentals(self, symbol: str) -> Dict[str, Any]: 
        """获取公司基本面或财报快照"""
        return {}
    def _sync_fetch(self, symbol: str, interval: str, limit: int) -> pd.DataFrame:
        """在独立线程中执行的阻塞任务"""
        ticker = yf.Ticker(symbol)
        
        # 雅虎的机制是给定 period 或 start/end。
        # 为了稳定获取 N 根，我们通常把 period 拉长，然后截取最后 limit 根。
        # 这里用一个小技巧：如果是分钟线，取近 60 天；如果是日线，取近 1 年。
        period = "60d" if "m" in interval else "1y"
        
        # 💡 注意：雅虎免费版有严格限制：1m 只能查近 7 天，5m 只能查近 60 天
        if interval == "1m":
            period = "7d"
            
        df = ticker.history(period=period, interval=interval)
        return df.tail(limit)

    def _format_symbol(self, symbol: str) -> str:
        """标的转换：HK.00700 -> 0700.HK, US.AAPL -> AAPL"""
        parts = symbol.split(".")
        if len(parts) == 2:
            market, code = parts[0], parts[1]
            if market.upper() == "HK":
                # 去除港股代码前面的 0 (富途是 00700，雅虎是 0700.HK)
                clean_code = code.lstrip('0')
                # 如果去掉 0 变成空了（比如 0000），补回一个 0，不过通常港股代码至少一位非零
                if not clean_code: clean_code = '0'
                # 补齐到 4 位 (这是雅虎习惯的港股格式)
                clean_code = clean_code.zfill(4) 
                return f"{clean_code}.HK"
            elif market.upper() == "US":
                return code
        return symbol