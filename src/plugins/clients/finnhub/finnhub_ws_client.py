import json
import logging
import asyncio
from typing import List, Callable, Optional
import websockets

logger = logging.getLogger("FinnhubWSClient")

class FinnhubWSClient:
    """
    Finnhub 实时流客户端 (独立封装版)
    专注于维护单一的长连接、心跳防掉线与指数退避重连。
    """
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.ws_url = f"wss://ws.finnhub.io?token={self.api_key}"
        self.on_message_callback: Optional[Callable] = None
        
        self.is_connected = False
        self.subscribed_symbols: List[str] = []
        self._ws = None
        self._running = False

    async def connect_and_run(self, symbols: List[str], on_message_callback: Callable):
        """接收订阅列表并保持连接 (支持无限重连的守护协程)"""
        if symbols:
            self.subscribed_symbols = symbols  
        self.on_message_callback = on_message_callback
            
        self._running = True
        retry_count = 0 
        base_delay = 5
        max_delay = 120
        
        while self._running:
            try:
                logger.info(f"🔗 正在连接 Finnhub WebSocket...")
                async with websockets.connect(
                    self.ws_url,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=None
                ) as ws:
                    self._ws = ws
                    self.is_connected = True
                    retry_count = 0
                    logger.info("🟢 Finnhub WebSocket 连接成功！")
                    
                    # 重新发送积压的订阅
                    for sym in self.subscribed_symbols:
                        finnhub_symbol = sym.split('.')[-1] if sym.startswith('US.') else sym
                        await self._send_subscribe(finnhub_symbol)

                    async for message in ws:
                        if not self._running:
                            break
                        data = json.loads(message)
                        
                        if data.get("type") == "ping":
                            continue
                            
                        try:
                            if self.on_message_callback:
                                # 兼容同步和异步回调
                                if asyncio.iscoroutinefunction(self.on_message_callback):
                                    await self.on_message_callback(data)
                                else:
                                    self.on_message_callback(data)
                        except Exception as cb_err:
                            logger.error(f"⚠️ WS 回调函数执行异常，已隔离: {cb_err}")

                if self._running:
                    logger.warning("⚠️ Finnhub WS 意外静默结束，准备重连...")
                    await asyncio.sleep(base_delay)

            except websockets.exceptions.ConnectionClosed as cc:
                logger.error(f"❌ Finnhub WS 被服务端主动关闭 | Code: {cc.code} | Reason: {cc.reason}")
                self._ws = None
                self.is_connected = False
                if self._running:
                    delay = min(base_delay * (2 ** retry_count), max_delay)
                    await asyncio.sleep(delay)
                    retry_count += 1
                    
            except Exception as e:
                self.is_connected = False
                self._ws = None
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.error(f"❌ Finnhub 连接断裂，{delay}秒后重连: {e}")
                if self._running:
                    await asyncio.sleep(delay)
                    retry_count += 1

    async def subscribe(self, symbols: list):
        for sym in symbols:
            clean_sym = sym.split('.')[-1] if sym.startswith('US.') else sym
            if clean_sym not in self.subscribed_symbols:
                self.subscribed_symbols.append(clean_sym)
                if self.is_connected and self._ws:
                    await self._send_subscribe(clean_sym)

    async def unsubscribe(self, symbols: list):
        for sym in symbols:
            clean_sym = sym.split('.')[-1] if sym.startswith('US.') else sym
            if clean_sym in self.subscribed_symbols:
                self.subscribed_symbols.remove(clean_sym)
                if self.is_connected and self._ws:
                    try:
                        await self._ws.send(json.dumps({"type": "unsubscribe", "symbol": clean_sym}))
                        logger.debug(f"📥 已向 Finnhub 发送退订: {clean_sym}")
                    except Exception as e:
                        logger.warning(f"退订 {clean_sym} 失败: {e}")

    async def _send_subscribe(self, symbol: str):
        msg = {"type": "subscribe", "symbol": symbol}
        try:
            if self._ws is None:
                raise Exception("WebSocket 未连接")
            await self._ws.send(json.dumps(msg))
            logger.debug(f"🌊 已向 Finnhub 发送订阅: {symbol}")
        except Exception as e:
            logger.warning(f"订阅 {symbol} 失败: {e}")
            
    async def close(self):
        self._running = False
        self.is_connected = False
        if self._ws:
            await self._ws.close()
            logger.info("🔌 Finnhub WebSocket 连接已安全关闭。")