import logging
import asyncio
import time
from typing import List

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus
from src.plugins.clients.ccxt_client import CCXTClient

logger = logging.getLogger("CryptoProvider")

class CryptoMarketProvider(BaseComponent):
    """
    🪙 加密资产 24/7 流式行情引擎 (Crypto Market Provider)
    职责：
    1. 通过 CCXT Pro 维持 WebSockets 长链接。
    2. 将交易所的 Tick 实时清洗并压入系统全局事件总线。
    """
    plugin_id = "CryptoMarketProvider"

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("CryptoMarketProvider", {})
        exchange_id = config.get("exchange_id", "binance")
        testnet = config.get("testnet", True)
        
        self.ccxt_client = CCXTClient(exchange_id=exchange_id, testnet=testnet)
        self.subscribed_symbols = set()
        self._tasks = {}
        self._running = False

    async def startup(self) -> None:
        self._running = True
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, source_plugin=self.plugin_id,
            provider_name=self.plugin_id, status=ConnectionStatus.CONNECTED
        ))
        logger.info("📡 Crypto 统一行情引擎点火！已成功切入 7x24 永续合约时空。")

    async def shutdown(self) -> None:
        self._running = False
        for task in self._tasks.values():
            if not task.done(): task.cancel()
        await self.ccxt_client.close()
        logger.info("🔌 Crypto 引擎已安全断开。")

    async def subscribe(self, symbols: List[str]):
        """挂载标的：仅拦截 CRYPTO. 开头的资产"""
        for sym in symbols:
            if sym.startswith("CRYPTO."):
                # 🌟 物理映射："CRYPTO.BTC" -> CCXT 币安永续格式 "BTC/USDT:USDT"
                base_coin = sym.replace("CRYPTO.", "")
                ccxt_sym = f"{base_coin}/USDT:USDT" 
                
                if ccxt_sym not in self._tasks:
                    self.subscribed_symbols.add(sym)
                    self._tasks[ccxt_sym] = asyncio.create_task(self._watch_ticker_loop(sym, ccxt_sym))
                    logger.info(f"🌊 [Crypto 挂载] 新增衍生品物理监控通道: {sym} 映射至 [{ccxt_sym}]")

    async def unsubscribe(self, symbols: List[str]):
        for sym in symbols:
            if sym in self.subscribed_symbols:
                self.subscribed_symbols.remove(sym)
                
    async def _watch_ticker_loop(self, internal_sym: str, ccxt_sym: str):
        """WebSockets 行情守护泵"""
        retry_count = 0
        while self._running:
            try:
                # 阻塞等待底层推送
                ticker = await self.ccxt_client.exchange.watch_ticker(ccxt_sym)
                
                price = float(ticker.get('last', 0.0))
                volume = float(ticker.get('baseVolume', 0.0))
                ts = ticker.get('timestamp')
                real_timestamp = ts / 1000.0 if ts else time.time()
                
                if price > 0:
                    entity = StockEntity(
                        symbol=internal_sym, price=price, volume=volume,
                        timestamp=real_timestamp, engine=self.ccxt_client.exchange_id.upper()
                    )
                    self.event_bus.publish(TickEvent(
                        timestamp=time.time(), source_plugin=self.plugin_id, entity=entity
                    ))
                retry_count = 0
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                delay = min(5 * (2 ** retry_count), 60)
                logger.debug(f"⚠️ Crypto 行情网络抖动 ({ccxt_sym}), {delay}s 后自愈重连: {e}")
                await asyncio.sleep(delay)
                retry_count += 1