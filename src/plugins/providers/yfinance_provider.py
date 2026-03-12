import logging
import asyncio
import time
import pandas as pd
import yfinance as yf
from datetime import datetime
from typing import Any, Dict, List, Optional, cast

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity

logger = logging.getLogger("YFinanceProvider")

class YFinanceProvider(BaseComponent):
    """
    雅虎财经行情驱动引擎 (v3.0 加固版)
    针对 yfinance 0.2.x 版本的 MultiIndex 结构和 API 变动进行了深度兼容。
    支持：实时 Tick 仿真、历史 K 线回补。
    """
    def on_init(self):
        # 内部映射表，用于快速转换时间尺度
        self.tf_map = {
            "1M": "1m", "2M": "2m", "5M": "5m", 
            "15M": "15m", "30M": "30m", "60M": "60m", 
            "1D": "1d", "1W": "1wk"
        }

    async def startup(self) -> None:
        logger.info("🌐 YFinance (雅虎财经) 行情引擎已点火，支持跨洋市场数据穿梭。")

    async def shutdown(self) -> None:
        logger.info("🌐 YFinance 行情引擎已安全熄火。")

    # ==========================================
    # ⚡ 实时流模拟：拉取最新 Tick 快照
    # ==========================================
    async def fetch_details(self, watch_list: List[str]) -> None:
        """
        核心逻辑：并发拉取监控列表的最新成交快照。
        """
        if not watch_list:
            return

        for symbol in watch_list:
            try:
                yf_symbol = self._format_symbol(symbol)
                
                # 🛡️ 架构核心：使用后台线程执行同步的网络 IO 请求，绝不阻塞主循环
                data: pd.DataFrame | None = await asyncio.to_thread(
                    self._sync_download, yf_symbol, period="1d", interval="1m"
                )
                
                if data is None or data.empty:
                    logger.warning(f"⚠️ [YFinance] 标的 {symbol} ({yf_symbol}) 当前无行情数据。")
                    continue
                
                # 标准化 DataFrame 结构 (处理 MultiIndex)
                df = self._standardize_df(data)
                
                # 获取最后一帧
                latest = df.iloc[-1]
                price = float(latest['close'])
                volume = int(latest['volume'])
                
                # 校验价格有效性，防止除零错误
                if price <= 0:
                    continue

                entity = StockEntity(
                    symbol=symbol,
                    price=price,
                    volume=volume,
                    timestamp=self.context.now_ts,
                    engine="YFinance"
                )
                
                # 发布 Tick 事件
                self.event_bus.publish(TickEvent(
                    timestamp=self.context.now_ts,
                    source_plugin="YFinanceProvider",
                    entity=entity
                ))
                
                logger.debug(f"📡 [行情流] {symbol:8} | 价格: {price:8.2f} | 量: {volume}")
                
            except Exception as e:
                logger.error(f"❌ [YFinance] 处理 {symbol} 实时数据失败: {e}")

    # ==========================================
    # 📜 历史回溯：拉取 K 线记忆
    # ==========================================
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:
        """
        为策略冷启动或分析提供历史切片。
        返回格式: List[Dict], 包含 open_price, close_price, high_price, low_price, volume, timestamp
        """
        yf_symbol = self._format_symbol(symbol)
        interval = self.tf_map.get(timeframe.upper(), "1d")
        
        # 根据请求长度智能计算拉取周期
        period = "60d" if "m" in interval else "1y"
        if interval == "1m": period = "7d"

        try:
            data: pd.DataFrame | None = await asyncio.to_thread(
                self._sync_download, yf_symbol, period=period, interval=interval
            )
            
            if data is None or data.empty:
                return []

            df = self._standardize_df(data).tail(limit)
            
            records = []
            for ts, row in df.iterrows():
                # 修复 Hashable 无 timestamp 属性问题
                if isinstance(ts, pd.Timestamp):
                    ts_val = ts.to_pydatetime().timestamp()
                elif isinstance(ts, datetime):
                    ts_val = ts.timestamp()
                else:
                    ts_val = time.time()
                records.append({
                    "timestamp": ts_val,
                    "open_price": float(row['open']),
                    "high_price": float(row['high']),
                    "low_price": float(row['low']),
                    "close_price": float(row['close']),
                    "volume": int(row['volume'])
                })
            
            logger.info(f"✅ [YFinance] 成功回补 {symbol} 历史残卷 ({len(records)} 根)。")
            return records

        except Exception as e:
            logger.error(f"❌ [YFinance] 历史回补崩溃 ({symbol}): {e}")
            return []

    # ==========================================
    # 🛠️ 内部私有工具方法
    # ==========================================
    def _sync_download(self, symbol: str, period: str, interval: str) -> pd.DataFrame | None:
        """执行同步下载的阻塞方法"""
        return yf.download(
            symbol, 
            period=period, 
            interval=interval, 
            progress=False, 
            auto_adjust=True, # 🌟 核心：自动调整除权除息价格
            group_by='ticker'
        )

    def _standardize_df(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        强力标准化引擎：
        1. 破除 MultiIndex。
        2. 统一小写列名。
        3. 确保包含必要字段。
        """
        # 1. 拍平 MultiIndex (如果雅虎返回了多级列)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        
        # 2. 统一列名为小写
        df.columns = [c.lower() for c in df.columns]
        
        # 3. 字段对齐 (兼容 adj close)
        if 'adj close' in df.columns and 'close' not in df.columns:
            df['close'] = df['adj close']
            
        return df[['open', 'high', 'low', 'close', 'volume']]

    def _format_symbol(self, symbol: str) -> str:
        """
        系统符号转换器：
        'HK.00700' -> '0700.HK'
        'US.AAPL'  -> 'AAPL'
        """
        parts = symbol.split(".")
        if len(parts) != 2:
            return symbol
            
        market, code = parts[0].upper(), parts[1]
        
        if market == "HK":
            # 港股需要补齐4位数字并加 .HK
            return f"{code.lstrip('0').zfill(4)}.HK"
        elif market == "US":
            # 美股直接返回代码
            return code
        return symbol

    def fetch_fundamentals(self, symbol: str) -> Dict[str, Any]:
        """基本面预留接口"""
        return {}