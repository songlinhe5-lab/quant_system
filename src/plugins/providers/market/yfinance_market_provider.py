import logging
import asyncio
import pandas as pd
import yfinance as yf
from typing import List, Dict, Any

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus

logger = logging.getLogger("YFinanceProvider")

class YFinanceMarketProvider(BaseComponent):
    """
    雅虎全能数据源 (兜底之王)
    特性: 
    1. IHistoricalProvider (负责全市场的冷启动历史拉取)
    2. IStreamingProvider (利用 REST 轮询提供最后的防线兜底)
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("YFinanceMarketProvider", {})
        self.poll_interval = config.get("poll_interval", 10.0) # 兜底时轮询频率
        self.subscribed_symbols = set()
        self.running = False
        self.polling_task = None

    async def startup(self):
        self.running = True
        logger.info("📡 YFinance 历史引擎与兜底轮询模块已就绪。")
        # 由于它是兜底，默认认为它是连通的 (REST API 没有状态)
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, source_plugin="YFinanceMarketProvider",
            provider_name="YFinanceMarketProvider", status=ConnectionStatus.CONNECTED
        ))

    async def shutdown(self):
        self.running = False
        if self.polling_task:
            self.polling_task.cancel()

    # ==========================================
    # 历史数据核心能力 (IHistoricalProvider)
    # ==========================================
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:
        tf_map = {"1M": "1m", "5M": "5m", "15M": "15m", "30M": "30m", "60M": "60m", "1D": "1d"}
        yf_interval = tf_map.get(timeframe.upper(), "1d")
        
        yf_symbol = symbol.split(".")[-1] if symbol.startswith("US.") else f"{symbol.split('.')[-1].lstrip('0').zfill(4)}.HK"
        period = "60d" if "m" in yf_interval else "1y"

        try:
            # 🌟 核心修复：弃用 yf.download，改用 Ticker().history() 确保一维列名的绝对稳定！
            def _fetch_data():
                ticker = yf.Ticker(yf_symbol)
                return ticker.history(period=period, interval=yf_interval)
                
            df = await asyncio.to_thread(_fetch_data)
            
            if df is None or df.empty: return []

            # 兼容性抹平：如果仍有极小概率出现 MultiIndex，强制拍平
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [col[-1] if isinstance(col, tuple) else col for col in df.columns]
            df.columns = [c.lower() for c in df.columns]
            
            records = []
            for raw_ts, row in df.tail(limit).iterrows():
                # 显式转换为 pd.Timestamp，确保类型兼容
                ts = pd.to_datetime(str(raw_ts))
                records.append({
                    "timestamp": ts.timestamp() if hasattr(ts, 'timestamp') else 0.0,
                    "open_price": float(row.get('open', row.get('close', 0.0))), # 即使 open 异常，用 close 兜底
                    "high_price": float(row.get('high', row.get('close', 0.0))),
                    "low_price": float(row.get('low', row.get('close', 0.0))),
                    "close_price": float(row.get('close', 0.0)),
                    "volume": int(row.get('volume', 0))
                })
            logger.debug(f"✅ YFinance 成功拉取 {symbol} 的 {len(records)} 根 {timeframe} 历史K线。")
            return records
        except Exception as e:
            logger.error(f"❌ YFinance 拉取历史失败 ({symbol}): {e}")
            return []

    # ==========================================
    # 轮询兜底能力 (IStreamingProvider)
    # ==========================================
    async def subscribe(self, symbols: List[str]):
        """接管网关分发的兜底流量"""
        self.subscribed_symbols = set(symbols)
        if not self.subscribed_symbols:
            return
            
        if not self.polling_task or self.polling_task.done():
            self.polling_task = asyncio.create_task(self._polling_loop())
            
    async def unsubscribe(self, symbols: List[str]):
        """取消订阅"""
        self.subscribed_symbols -= set(symbols)
        if self.polling_task and not self.subscribed_symbols:
            self.polling_task.cancel()
            self.polling_task = None


    async def _polling_loop(self):
        while self.running and self.subscribed_symbols:
            for symbol in list(self.subscribed_symbols):
                try:
                    yf_symbol = symbol.split(".")[-1] if symbol.startswith("US.") else f"{symbol.split('.')[-1].lstrip('0').zfill(4)}.HK"
                    ticker = yf.Ticker(yf_symbol)
                    
                    def fetch_snap():
                        return ticker.history(period="1d", interval="1m")
                        
                    data = await asyncio.to_thread(fetch_snap)
                    
                    if not data.empty:
                        latest = data.iloc[-1]
                        entity = StockEntity(
                            symbol=symbol,
                            price=float(latest['Close']),
                            volume=int(latest['Volume']),
                            timestamp=self.context.now_ts,
                            engine="YFinanceMarketProvider"
                        )
                        self.event_bus.publish(TickEvent(
                            timestamp=self.context.now_ts, source_plugin="YFinanceMarketProvider", entity=entity
                        ))
                except Exception:
                    pass
            await asyncio.sleep(self.poll_interval)