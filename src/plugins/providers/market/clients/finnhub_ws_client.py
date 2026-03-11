import json
import logging
import asyncio
from typing import List
import websockets

logger = logging.getLogger("FinnhubClient")

class FinnhubWSClient:
    """Finnhub 实时流客户端"""
    def __init__(self, api_key: str, on_message_callback):
        self.api_key = api_key
        self.ws_url = f"wss://ws.finnhub.io?token={self.api_key}"
        self.on_message_callback = on_message_callback
        self.is_connected = False
        self.subscribed_symbols: List[str] = []
        self._ws = None

    async def connect_and_run(self, symbols: List[str]):
        """
        接收订阅列表并保持连接
        :param symbols: 初始需要订阅的股票代码列表，如 ["AAPL", "TSLA"]
        """
        self.subscribed_symbols = symbols  # 持久化存储，供重连时使用
        etry_count = 0
        base_delay = 5   # 基础冷却 5 秒
        max_delay = 120  # 最大冷却 2 分钟
        while True:
            try:
                logger.info(f"🔗 正在连接 Finnhub WebSocket...")
                # 🌟 修复 1：注入 ping_interval 和 ping_timeout，维持强心跳，防止被服务端粗暴踢下线
                async with websockets.connect(
                    self.ws_url,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=None
                ) as ws:
                    self._ws = ws
                    self.is_connected = True
                    retry_count = 0  # 🌟 修复 2：连接成功，重置冷却计数器
                    logger.info("🟢 Finnhub WebSocket 连接成功！")
                    
                    # 重新发送订阅
                    for sym in self.subscribed_symbols:
                        # 🌟 防腐层：将系统的 US.AAPL 翻译为 Finnhub 认识的 AAPL
                        finnhub_symbol = sym.split('.')[-1] if sym.startswith('US.') else sym
                        await self._send_subscribe(finnhub_symbol)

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
                
                # 🌟 修复 3：指数退避重连算法，彻底告别 429 封禁
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.error(f"❌ Finnhub 连接断裂，{delay}秒后重连: {e}")
                await asyncio.sleep(delay)
                retry_count += 1

    async def subscribe(self, symbols: list):
        """订阅新标的"""
        for sym in symbols:
            # 剥离前缀: US.AAPL -> AAPL
            clean_sym = sym.split('.')[-1]
            if clean_sym not in self.subscribed_symbols:
                self.subscribed_symbols.append(clean_sym)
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
            
    # async def close(self):
    #     if self._ws:
    #         await self._ws.close()
    #         logger.info("🔌 Finnhub WebSocket 已关闭。")