import logging
import asyncio
import json
import websockets
from typing import List

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus

logger = logging.getLogger("FinnhubProvider")

class FinnhubMarketProvider(BaseComponent):
    """
    Finnhub 美股高速 WebSocket 行情源
    专精领域: 美股 (US) 实时推流
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("FinnhubMarketProvider", {})
        self.api_key = config.get("api_key", "demo")
        self.ws_url = f"wss://ws.finnhub.io?token={self.api_key}"
        self.subscribed_symbols = set()
        self.ws_connection = None
        self.running = False

    async def startup(self):
        self.running = True
        logger.info("📡 Finnhub 美股流媒体引擎已加载。")

    async def shutdown(self):
        self.running = False
        if self.ws_connection:
            await self.ws_connection.close()
        logger.info("🔌 Finnhub 引擎已断开。")

    async def subscribe(self, symbols: List[str]):
        """接收网关分配的标的，仅提取 US 市场标的进行订阅"""
        us_symbols = [s for s in symbols if s.startswith("US.")]
        if not us_symbols:
            return

        for sym in us_symbols:
            self.subscribed_symbols.add(sym)

        # 如果未连接，则启动长连接任务
        # 使用 .open 属性判断是最安全的方式，结合 getattr 防止低版本兼容问题
        if not self.ws_connection or not getattr(self.ws_connection, "open", False):
            asyncio.create_task(self._ws_loop())
        else:
            # 增量订阅
            for sym in us_symbols:
                finnhub_sym = sym.split(".")[-1]
                await self.ws_connection.send(json.dumps({"type": "subscribe", "symbol": finnhub_sym}))

    async def unsubscribe(self, symbols: List[str]):
        """取消订阅指定标的"""
        us_symbols = [s for s in symbols if s.startswith("US.")]

        for sym in us_symbols:
            finnhub_sym = sym.split(".")[-1]
            if self.ws_connection and getattr(self.ws_connection, "open", False):
                await self.ws_connection.send(json.dumps({"type": "unsubscribe", "symbol": finnhub_sym}))
            self.subscribed_symbols.discard(sym)
    async def _ws_loop(self):
        while self.running:
            try:
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin="FinnhubMarketProvider",
                    provider_name="FinnhubMarketProvider", status=ConnectionStatus.CONNECTING
                ))
                
                async with websockets.connect(self.ws_url) as websocket:
                    self.ws_connection = websocket
                    self.event_bus.publish(ProviderStatusEvent(
                        timestamp=self.context.now_ts, source_plugin="FinnhubMarketProvider",
                        provider_name="FinnhubMarketProvider", status=ConnectionStatus.CONNECTED
                    ))
                    logger.info("✅ Finnhub WebSocket 连接成功！")

                    # 发送初始订阅
                    for sym in self.subscribed_symbols:
                        finnhub_sym = sym.split(".")[-1]
                        await websocket.send(json.dumps({"type": "subscribe", "symbol": finnhub_sym}))

                    async for message in websocket:
                        if isinstance(message, bytes):
                            message = message.decode('utf-8')
                            self._process_message(message)

            except Exception as e:
                logger.error(f"❌ Finnhub WS 异常断开: {e}")
                self.ws_connection = None
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin="FinnhubMarketProvider",
                    provider_name="FinnhubMarketProvider", status=ConnectionStatus.ERROR
                ))
                await asyncio.sleep(5) # 熔断重试机制

    def _process_message(self, message: str):
        try:
            data = json.loads(message)
            if data.get("type") == "trade":
                for trade in data.get("data", []):
                    # Finnhub 返回的 symbol 如 AAPL，还原为 US.AAPL
                    sys_symbol = f"US.{trade['s']}" 
                    if sys_symbol in self.subscribed_symbols:
                        entity = StockEntity(
                            symbol=sys_symbol,
                            price=float(trade['p']),
                            volume=int(trade['v']),
                            timestamp=trade['t'] / 1000.0,
                            engine="Finnhub"
                        )
                        self.event_bus.publish(TickEvent(
                            timestamp=self.context.now_ts,
                            source_plugin="FinnhubMarketProvider",
                            entity=entity
                        ))
        except Exception:
            pass