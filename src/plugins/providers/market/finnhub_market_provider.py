import logging
import asyncio
import json
import os
import websockets
from typing import List

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus

logger = logging.getLogger("FinnhubMarketProvider")

class FinnhubMarketProvider(BaseComponent):
    """
    Finnhub 美股高速 WebSocket 行情源 (v2.4 指数退避版)
    特性: 
    1. 彻底解决多重任务导致的风暴重连 (Flapping) 死锁与互踢。
    2. 注入强制心跳 (ping_interval)，防止防火墙掐断。
    3. 精准捕获 401 (鉴权失败) 与 429 (IP限流)，引入指数退避休眠 (最高24小时)。
    4. 增强动态挂载日志，移除脆弱的 open 属性强校验。
    """
    def on_init(self) -> None:
        # config = self.context.config.get("plugin_configs", {}).get("FinnhubMarketProvider", {})
        self.api_key = os.getenv("FINNHUB_API_KEY", "demo") # config.get("api_key", "demo")
        self.ws_url = f"wss://ws.finnhub.io?token={self.api_key}"
        self.subscribed_symbols = set()
        self.ws_connection = None
        self.running = False
        self._loop_task = None  # 🌟 唯一任务锁，防止内部生出多胞胎互相抢占连接
        
        # 🌟 限流惩罚计数器
        self.retry_count_429 = 0 

    async def startup(self):
        self.running = True
        if not self.api_key or self.api_key == "demo":
            logger.error("🚨 [致命配置] Finnhub API Key 为空或为 'demo'！您将遭遇 HTTP 401 拒绝访问！请前往 finnhub.io 注册并在 config.yaml 中配置。")
        else:
            logger.info("📡 Finnhub 引擎点火！正在提前建立 WebSocket 战备连接...")
            # 🌟 核心修复：启动时直接拉起底层连接，提前向网关申报 CONNECTED 状态，打破分配死锁
            if self._loop_task is None or self._loop_task.done():
                self._loop_task = asyncio.create_task(self._ws_loop())

    async def shutdown(self):
        self.running = False
        if self._loop_task and not self._loop_task.done():
            self._loop_task.cancel()
        if self.ws_connection:
            await self.ws_connection.close()
        logger.info("🔌 Finnhub 引擎已断开。")

    async def subscribe(self, symbols: List[str]):
        """接收网关分配的标的，仅提取 US 市场标的进行订阅"""
        us_symbols = [s for s in symbols if s.startswith("US.")]
        if not us_symbols:
            return

        added_symbols = []
        for sym in us_symbols:
            if sym not in self.subscribed_symbols:
                self.subscribed_symbols.add(sym)
                added_symbols.append(sym)
                
        if not added_symbols: return

        if self.ws_connection:
            for sym in us_symbols:
                finnhub_sym = sym.split(".")[-1]
                try:
                    # 🌟 增加发送保护，防止网络波动导致协程静默崩溃
                    await self.ws_connection.send(json.dumps({"type": "subscribe", "symbol": finnhub_sym}))
                    logger.info(f"📤 [动态挂载] 成功向 Finnhub 发送底层监控指令: {sym}")
                except Exception as e:
                    logger.error(f"⚠️ 发送订阅指令失败 ({sym}): {e}")
        else:
            logger.info(f"⏳ [缓冲列队] Finnhub 尚未连通，标的 {added_symbols} 已加入缓冲池，连通后将自动补发。")

    async def unsubscribe(self, symbols: List[str]):
        """取消订阅指定标的"""
        us_symbols = [s for s in symbols if s.startswith("US.")]
        for sym in us_symbols:
            if sym in self.subscribed_symbols:
                self.subscribed_symbols.discard(sym)
                finnhub_sym = sym.split(".")[-1]
                if self.ws_connection:
                    try:
                        await self.ws_connection.send(json.dumps({"type": "unsubscribe", "symbol": finnhub_sym}))
                        logger.info(f"📥 [动态卸载] 成功向 Finnhub 发送退订指令: {sym}")
                    except Exception:
                        pass
    async def _ws_loop(self):
        while self.running:
            try:
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin="FinnhubMarketProvider",
                    provider_name="FinnhubMarketProvider", status=ConnectionStatus.CONNECTING
                ))
                
                # 🌟 增加 ping_interval=20 保持活跃，防止中间件/防火墙静默掐断
                async with websockets.connect(self.ws_url, ping_interval=20, ping_timeout=20) as websocket:
                    self.ws_connection = websocket
                    # 🌟 成功连通，重置所有惩罚计数器
                    self.retry_count_429 = 0 
                    self.event_bus.publish(ProviderStatusEvent(
                        timestamp=self.context.now_ts, source_plugin="FinnhubMarketProvider",
                        provider_name="FinnhubMarketProvider", status=ConnectionStatus.CONNECTED
                    ))
                    # 🌟 优化日志提示，消除误解
                    queue_status = list(self.subscribed_symbols) if self.subscribed_symbols else "空 (等待网关下发)"
                    logger.info(f"✅ Finnhub WebSocket 战备连接已打通！当前缓冲列队: {queue_status}")

                    # 将积压的订阅全数发送
                    for sym in self.subscribed_symbols:
                        finnhub_sym = sym.split(".")[-1]
                        await websocket.send(json.dumps({"type": "subscribe", "symbol": finnhub_sym}))

                    async for message in websocket:
                        msg_str = message.decode('utf-8') if isinstance(message, bytes) else str(message)
                        self._process_message(msg_str)
            except websockets.exceptions.ConnectionClosed as cc:
                # 🌟 精准捕获并打印服务端踢人的真实理由
                logger.error(f"❌ Finnhub WS 被服务端主动关闭 | Code: {cc.code} | Reason: {cc.reason}")
                await self._handle_disconnect()
            except Exception as e:
                # 兼容 websockets 新老版本异常
                error_msg = str(e)
                status_code = getattr(e, "status_code", 0)
                resp_code = getattr(getattr(e, "response", None), "status_code", 0)
                
                is_401 = "401" in error_msg or status_code == 401 or resp_code == 401
                is_429 = "429" in error_msg or status_code == 429 or resp_code == 429
                
                if is_401:
                    logger.error("❌ [API 鉴权失败] Finnhub 拒绝访问 (HTTP 401)！请检查 API Key。引擎将休眠 60 秒防止封禁。")
                    await self._handle_disconnect(sleep_time=60)
                elif is_429:
                    # 🌟 核心升级：指数退避惩罚机制，最高锁定 24 小时 (86400 秒)
                    sleep_time = min(60 * (2 ** self.retry_count_429), 86400)
                    hours, remainder = divmod(sleep_time, 3600)
                    minutes, seconds = divmod(remainder, 60)
                    time_str = f"{int(hours)}小时 {int(minutes)}分钟" if hours > 0 else f"{int(minutes)}分钟"
                    
                    logger.error(f"🚨 [严重限流] Finnhub 触发 IP 封禁 (HTTP 429)！已被服务器拉黑，触发第 {self.retry_count_429 + 1} 级惩罚机制，退避休眠 {time_str}。")
                    self.retry_count_429 += 1
                    await self._handle_disconnect(sleep_time=sleep_time)
                else:
                    logger.error(f"❌ Finnhub WS 网络层意外断开: {type(e).__name__} - {e}")
                    await self._handle_disconnect(sleep_time=5)

    async def _handle_disconnect(self, sleep_time: int = 5):
        """统一的断开清理与休眠逻辑"""
        self.ws_connection = None
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, source_plugin="FinnhubMarketProvider",
            provider_name="FinnhubMarketProvider", status=ConnectionStatus.ERROR
        ))
        if self.running:
            await asyncio.sleep(sleep_time)
            
    def _process_message(self, message: str):
        try:
            data = json.loads(message)
            # 🌟 新增：精准拦截服务端报错 (例如不支持的免费标的)
            if data.get("type") == "error":
                logger.warning(f"⚠️ Finnhub 服务端警告: {data.get('msg')}")
                return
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