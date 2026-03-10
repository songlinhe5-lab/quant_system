import json
import logging
import asyncio
import websockets

logger = logging.getLogger("FinnhubClient")

class FinnhubWSClient:
    """Finnhub 实时流客户端"""
    def __init__(self, api_key: str, on_message_callback):
        self.api_key = api_key
        self.ws_url = f"wss://ws.finnhub.io?token={self.api_key}"
        self.on_message_callback = on_message_callback
        self.is_connected = False
        self.subscribed_symbols = set()
        self._ws = None

    async def connect_and_run(self):
        while True:
            try:
                logger.info(f"🔗 正在连接 Finnhub WebSocket...")
                async with websockets.connect(self.ws_url) as ws:
                    self._ws = ws
                    self.is_connected = True
                    logger.info("🟢 Finnhub WebSocket 连接成功！")
                    
                    # 重新发送订阅
                    for sym in self.subscribed_symbols:
                        await self._send_subscribe(sym)

                    async for message in ws:
                        data = json.loads(message)
                        # 如果收到 ping，通常 websockets 库会自动回 pong，但遇到业务级通知可以打日志
                        if data.get("type") == "ping":
                            continue
                        # 将收到的原始字典抛给主 Provider
                        await self.on_message_callback(data)
                        
            except Exception as e:
                self.is_connected = False
                self._ws = None
                logger.error(f"❌ Finnhub 连接断裂，3秒后重连: {e}")
                await asyncio.sleep(3)

    async def subscribe(self, symbols: list):
        """订阅新标的"""
        for sym in symbols:
            # 剥离前缀: US.AAPL -> AAPL
            clean_sym = sym.split('.')[-1]
            if clean_sym not in self.subscribed_symbols:
                self.subscribed_symbols.add(clean_sym)
                if self.is_connected and self._ws:
                    await self._send_subscribe(clean_sym)

    async def _send_subscribe(self, symbol: str):
        msg = {"type": "subscribe", "symbol": symbol}
        try:
            if self._ws is None:
                raise Exception("WebSocket 未连接")
            await self._ws.send(json.dumps(msg))
            logger.debug(f"🌊 已向 Finnhub 发送订阅: {symbol}")
        except Exception as e:
            logger.warning(f"订阅 {symbol} 失败: {e}")