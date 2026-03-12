import logging
import asyncio
from typing import List

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus
from src.plugins.providers.market.parsers.hk_market_parser import HKMarketParser
from src.plugins.providers.market.clients.futu_lv2_client import FutuLV2Client

logger = logging.getLogger("FutuProvider")

class FutuMarketProvider(BaseComponent):
    """
    Futu 港美股高速 LV2 行情源
    专精领域: 港股 (HK) 主力推流，美股 (US) 备用推流
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("FutuMarketProvider", {})
        self.futu_host = config.get("futu_host", "127.0.0.1")
        self.futu_port = config.get("futu_port", 11111)
        self.subscribed_symbols = set()
        self.futu_client = None
        self.running = False

    async def startup(self):
        self.running = True
        logger.info("📡 Futu 统一行情引擎已加载。")

    async def shutdown(self):
        self.running = False
        if self.futu_client:
            self.futu_client.close()
        logger.info("🔌 Futu 引擎已断开。")

    async def subscribe(self, symbols: List[str]):
        """接收网关分配的标的"""
        if not symbols: return
        
        self.subscribed_symbols = set(symbols)
        if not self.futu_client or not self.futu_client.is_connected:
            asyncio.create_task(self._futu_streaming_engine())
        else:
            self.futu_client.connect_and_subscribe(list(self.subscribed_symbols))

    async def unsubscribe(self, symbols: List[str]):
        """取消网关分配的标的"""
        if not symbols: return
        
        self.subscribed_symbols = set(symbols)
        if self.futu_client:
            self.futu_client.close()

    def _on_futu_tick_received(self, symbol: str, price: float, volume: int):
        entity = HKMarketParser.parse_futu_tick(symbol, price, volume, self.context.now_ts)
        entity.engine = "FutuOpenD"
        self.event_bus.publish(TickEvent(
            timestamp=self.context.now_ts,
            source_plugin="FutuMarketProvider",
            entity=entity
        ))

    async def _futu_streaming_engine(self):
        retry_count = 0
        base_delay, max_delay = 5, 120
        self.futu_client = FutuLV2Client(self.futu_host, self.futu_port, self._on_futu_tick_received)

        while self.running and self.subscribed_symbols:
            self.event_bus.publish(ProviderStatusEvent(
                timestamp=self.context.now_ts, source_plugin="FutuMarketProvider",
                provider_name="FutuMarketProvider", status=ConnectionStatus.CONNECTING
            ))
            
            success = self.futu_client.connect_and_subscribe(list(self.subscribed_symbols))
            
            if success:
                retry_count = 0
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin="FutuMarketProvider",
                    provider_name="FutuMarketProvider", status=ConnectionStatus.CONNECTED
                ))
                logger.info(f"✅ Futu OpenD 连接成功！负责监听 {len(self.subscribed_symbols)} 个标的。")
                
                while self.running and self.futu_client.is_connected:
                    await asyncio.sleep(1)
                    
            if self.running:
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin="FutuMarketProvider",
                    provider_name="FutuMarketProvider", status=ConnectionStatus.ERROR
                ))
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.warning(f"⏳ Futu 异常脱机，{delay} 秒后重试...")
                await asyncio.sleep(delay)
                retry_count += 1