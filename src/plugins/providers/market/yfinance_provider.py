import logging
import asyncio
import pandas as pd
import yfinance as yf
from typing import List, Dict, Any, cast

# 🌟 强行继承刚刚写好的契约
from src.core.component import BaseComponent
from src.core.context import SystemContext
from src.core.event_bus import EventBus

logger = logging.getLogger("YFinanceProvider")

class YFinanceProvider(BaseComponent):
    """
    雅虎财经历史数据穿梭机。
    特点：免费、无需 Token、支持美股/加密货币/部分港A股。
    架构防护：使用 asyncio.to_thread 彻底隔离 yfinance 的同步阻塞，采用 yf.download 规避 Ticker 解析崩溃。
    """
    def on_init(self) -> None:
        pass

    async def startup(self) -> None:
        logger.info("🟢 [YFinance] 已挂载，准备好从雅虎白嫖历史 K 线。")

    async def shutdown(self) -> None:
        logger.info("🛑 [YFinance] 已下线。")

    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:
        logger.info(f"⏳ [YFinance] 正在向雅虎请求 {symbol} 的 {limit} 根 {timeframe} K线...")

        # 1. 将系统的 Timeframe 翻译成 YFinance 的周期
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
            data = data.reset_index()
            
            # 提取时间列 (不同版本的 yfinance 可能返回 Date 或 Datetime)
            time_col = 'Datetime' if 'Datetime' in data.columns else 'Date' if 'Date' in data.columns else 'index'
            
            if time_col not in data.columns:
                logger.error(f"❌ [YFinance] {symbol} 返回的数据中找不到时间列！")
                return []
            
            # 🌟 强力时区转换防腐层：雅虎的数据带有时区，转换为系统标准时间格式前先剥离
            if data[time_col].dt.tz is not None:
                data[time_col] = data[time_col].dt.tz_convert('Asia/Shanghai')
                
            data['timestamp'] = data[time_col].dt.strftime('%Y-%m-%d %H:%M:%S')

            # 重命名雅虎默认的大写列名为系统标准小写
            rename_map = {
                'Open': 'open_price', 'High': 'high_price', 
                'Low': 'low_price', 'Close': 'close_price', 'Volume': 'volume'
            }
            data.rename(columns=rename_map, inplace=True)

            # 裁切出我们需要的列
            required_cols = ['timestamp', 'open_price', 'high_price', 'low_price', 'close_price', 'volume']
            
            # 检查缺失列，防止新版 API 篡改表头
            missing_cols = [c for c in required_cols if c not in data.columns]
            if missing_cols:
                logger.error(f"❌ [YFinance] {symbol} 缺失必要字段: {missing_cols}")
                return []
                
            clean_df = data[required_cols]

            # 🌟 安全类型转换（逐行过滤掉雅虎可能返回的 NaN 脏数据）
            records = []
            for _, row in clean_df.iterrows():
                try:
                    if pd.isna(row['close_price']):
                        continue
                    records.append({
                        "timestamp": str(row['timestamp']),
                        "open_price": float(row['open_price']),
                        "high_price": float(row['high_price']),
                        "low_price": float(row['low_price']),
                        "close_price": float(row['close_price']),
                        "volume": int(row['volume'])
                    })
                except Exception:
                    continue
            
            logger.info(f"✅ [YFinance] 成功捞取 {symbol} 历史残卷 ({len(records)} 根)。")
            return cast(List[Dict[str, Any]], records)

        except Exception as e:
            logger.error(f"❌ [YFinance] 拉取 {symbol} 历史数据时发生异常: {e}", exc_info=True)
            return []

    async def fetch_fundamentals(self, symbol: str) -> Dict[str, Any]: 
        """获取公司基本面或财报快照"""
        return {}

    def _sync_fetch(self, symbol: str, interval: str, limit: int) -> pd.DataFrame:
        """在独立线程中执行的阻塞任务"""
        # 巧妙计算抓取区间，避免取太多拖慢速度，取太少不够 limit
        period = "60d" if "m" in interval else "1y"
        if interval == "1m":
            period = "7d"
            
        # 🌟 绝杀改造：使用 yf.download 替代 yf.Ticker(symbol).history() 
        # download 直接走底层端点，不会因为元数据缺失报 'NoneType' 错误
        df = yf.download(symbol, period=period, interval=interval, progress=False)
        
        if df is None or df.empty:
            return pd.DataFrame()
            
        # 🌟 降维打击：新版 yfinance (>=0.2.40) 返回的是 MultiIndex 列名，比如 ('Close', 'AAPL')
        # 如果不 droplevel，后面的 df['Close'] 会直接报错引发雪崩
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.droplevel(1)
            
        return df.tail(limit)

    def _format_symbol(self, symbol: str) -> str:
        """标的转换：HK.00700 -> 0700.HK, US.AAPL -> AAPL"""
        parts = symbol.split(".")
        if len(parts) == 2:
            market, code = parts[0], parts[1]
            if market.upper() == "HK":
                clean_code = code.lstrip('0')
                if not clean_code: clean_code = '0'
                clean_code = clean_code.zfill(4) 
                return f"{clean_code}.HK"
            elif market.upper() == "US":
                return code
        return symbol