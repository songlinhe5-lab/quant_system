# src/plugins/providers/us_market_gateway.py
import os
import json
import logging
import asyncio
import aiohttp
import yfinance as yf
from datetime import datetime
from dotenv import load_dotenv

from core.component import BaseComponent
from src.core.models import TickEvent, StockEntity
from src.core.event_bus import EventBus
from src.core.context import SystemContext

load_dotenv(override=True)
logger = logging.getLogger("USMarketGateway")

class USMarketGatewayProvider(BaseComponent):
    # def __init__(self, event_bus: EventBus, context: SystemContext):
    #     self.event_bus = event_bus
    #     self.context = context
    #     self.running = False
        
    #     # 1. 密钥加载 (从 .env)
    #     self.alpaca_key = os.getenv("ALPACA_API_KEY", "")
    #     self.alpaca_secret = os.getenv("ALPACA_API_SECRET", "")
    #     self.finnhub_key = os.getenv("FINNHUB_API_KEY", "")
        
    #     # 2. 配置加载 (从 config.yaml)
    #     config = self.context.config.get("plugin_configs", {}).get("USMarketGateway", {})
    #     self.symbols = self.context.config.get("strategy_params", {}).get("watch_list", ["AAPL"])
    #     self.poll_interval = config.get("poll_interval", 10) # 默认10秒，防止触发 Finnhub 60/min 限流
        
    #     # 3. 状态锁：用于判断 WS 是否存活，决定是否激活轮询兜底
    #     self.ws_active = False 

    #     logger.info(f"🔑 Keys Loaded | Alpaca: {bool(self.alpaca_key)} | Finnhub: {bool(self.finnhub_key)}")

    def on_init(self):
        self.alpaca_key = os.getenv("ALPACA_API_KEY", "")
        self.alpaca_secret = os.getenv("ALPACA_API_SECRET", "")
        self.finnhub_key = os.getenv("FINNHUB_API_KEY", "")
        self.config = self.plugin_config.get("USMarketGateway", {})
        self.symbols = self.config .get("strategy_params", {}).get("watch_list", ["AAPL"])
        self.poll_interval = self.config.get("poll_interval", 10)
        self.ws_active = False
        self.running = False
        logger.info(f"🔑 Keys Loaded | Alpaca: {bool(self.alpaca_key)} | Finnhub: {bool(self.finnhub_key)}")

    async def startup(self) -> None:
        self.running = True
        logger.info(f"🚀 US Market Gateway 启动 | 监控: {self.symbols}")
        
        # 同时启动双引擎：流式监听引擎 + 轮询兜底引擎
        asyncio.create_task(self._streaming_engine())
        asyncio.create_task(self._polling_engine())

    async def shutdown(self) -> None:
        self.running = False
        logger.info("🛑 US Market Gateway 已关闭")

    # ==========================================
    # 🌊 引擎一：WebSocket 流式监听 (Alpaca IEX)
    # ==========================================
    async def _streaming_engine(self):
        """主引擎：负责连接 Alpaca 获取毫秒级实时流"""
        if not self.alpaca_key or not self.alpaca_secret:
            logger.warning("⚠️ 未配置 Alpaca 密钥，系统将直接降级为 REST 轮询模式。")
            return

        ws_url = "wss://stream.data.alpaca.markets/v2/iex"
        
        # 🌟 进退策略状态机
        retry_count = 0
        base_delay = 5   # 基础冷却时间 5 秒
        max_delay = 120  # 最大冷却时间 2 分钟
        
        while self.running:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.ws_connect(ws_url, heartbeat=15.0) as ws:
                        logger.info("🟢 成功连接到 Alpaca WebSocket")
                        # 1. 发送鉴权信息
                        auth_msg = {"action": "auth", "key": self.alpaca_key, "secret": self.alpaca_secret}
                        await ws.send_json(auth_msg)
                        # 2. 监听鉴权结果与订阅
                        async for msg in ws:
                            if not self.running:
                                break
                            data = json.loads(msg.data)
                            for item in data:
                                # 🚨 新增：捕获并打印 Alpaca 的所有系统级回复，查明死因！
                                msg_type = item.get('T')
                                
                                if msg_type == 'error':
                                    logger.error(f"❌ Alpaca 服务端拒绝连接，原因: {item.get('msg')}")
                                    # 如果是权限/连接超限问题，主动断开进入冷却
                                    await ws.close()
                                    break
                                    
                                if item.get('T') == 'success' and item.get('msg') == 'authenticated':
                                    # 鉴权成功，发送订阅请求
                                    sub_msg = {"action": "subscribe", "trades": self.symbols}
                                    await ws.send_json(sub_msg)
                                    self.ws_active = True # 开启流式标志位，压制轮询引擎
                                    retry_count = 0 # 🌟 连接成功，冷却器清零
                                    logger.info(f"🔓 Alpaca 鉴权成功！发送订阅指令: {self.symbols}")
                                elif msg_type == 'success' and item.get('msg') == 'connected':
                                    logger.debug("🤝 Alpaca 握手确认。")
                                elif item.get('T') == 't': # 收到 't' (Trade成交) 事件
                                    self._publish_tick(
                                        symbol=item.get('S'),
                                        price=float(item.get('p')),
                                        volume=int(item.get('s')),
                                        source="Alpaca_WS"
                                    )
                                    
                        # 🚨 如果代码执行到这里，说明 async for 被打破（服务器主动断开了连接）
                        logger.warning("⚠️ Alpaca WebSocket 连接被服务端主动断开 (流式循环退出)。")
                        self.ws_active = False
                        
            except Exception as e:
                self.ws_active = False # 流式中断，释放轮询引擎
                logger.error(f"💥 WebSocket 连接异常: {e}")
            
            # 断线重连前的冷静期
            if self.running:
                # 冷却时间：5s -> 10s -> 20s -> 40s -> 80s -> 120s(封顶)
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.warning(f"⏳ 触发进退防封锁策略，{delay} 秒后尝试第 {retry_count + 1} 次重连...")
                await asyncio.sleep(delay)
                retry_count += 1

    # ==========================================
    # 🛡️ 引擎二：REST 瀑布轮询兜底 (Finnhub -> yfinance)
    # ==========================================
    async def _polling_engine(self):
        """备用引擎：当 WS 断开或未配置时，接管行情获取"""
        last_state = self.ws_active  # 记录上一次的状态
        
        while self.running:
            # 🚨 状态切换播报
            if last_state != self.ws_active:
                if not self.ws_active:
                    logger.warning("🔄 [架构降级] 流式引擎失效，已平滑切换为 REST 轮询兜底模式！")
                else:
                    logger.info("🌊 [架构升级] 流式引擎已恢复，REST 轮询自动进入休眠压制状态。")
            
            last_state = self.ws_active
        
            # 如果流式未激活，执行轮询
            if not self.ws_active:
                tasks = [self._fetch_fallback(sym) for sym in self.symbols]
                await asyncio.gather(*tasks)
            
            await asyncio.sleep(self.poll_interval)

    async def _fetch_fallback(self, symbol: str):
        """瀑布式降级：Finnhub -> yfinance"""
        data = await self._try_finnhub(symbol)
        source = "Finnhub_REST"
        
        if not data:
            data = await self._try_yfinance(symbol)
            source = "yfinance_Scraper"
            
        if data:
            self._publish_tick(symbol, data['price'], data['volume'], source)
        else:
            logger.error(f"❌ [{symbol}] 所有后备数据源均失效！")

    async def _try_finnhub(self, symbol: str):
        if not self.finnhub_key: return None
        url = f"https://finnhub.io/api/v1/quote?symbol={symbol}&token={self.finnhub_key}"
        try:
            async with aiohttp.ClientSession() as session:
                timeout = aiohttp.ClientTimeout(total=3)
                async with session.get(url, timeout=timeout) as resp:
                    if resp.status == 200:
                        res = await resp.json()
                        if res.get('c'):
                            return {'price': float(res['c']), 'volume': int(res.get('v', 0))}
                    elif resp.status == 429:
                        logger.warning("🚦 Finnhub 触发限流 (429)！")
        except Exception:
            pass
        return None

    async def _try_yfinance(self, symbol: str):
        try:
            # 线程池隔离同步的 yfinance 调用，保护 asyncio 循环
            ticker = await asyncio.to_thread(yf.Ticker, symbol)
            info = await asyncio.to_thread(lambda: ticker.fast_info)
            last_price = info.get('last_price')
            last_volume = info.get('last_volume', 0)
            price = float(last_price) if last_price is not None else 0.0
            volume = int(last_volume) if last_volume is not None else 0
            return {'price': price, 'volume': volume}
        except Exception as e:
            logger.debug(f"yfinance 兜底失败 [{symbol}]: {e}")
            return None

    # ==========================================
    # 🧱 防腐层 (ACL)：统一数据出口
    # ==========================================
    def _publish_tick(self, symbol: str, price: float, volume: int, source: str):
        """将不同格式的底层数据，洗成标准 TickEvent 并上总线"""
        event = TickEvent(
            event_id=f"TICK_{symbol}_{int(datetime.now().timestamp())}",
            source_plugin=f"USMarketGateway_{source}",
            entity=StockEntity(
                symbol=symbol,
                price=price,
                volume=volume,
                timestamp=self.context.clock.now,
                engine=f"USMarketGateway_{source}"
            )
        )
        self.event_bus.publish(event)
        logger.info(f"📊 [{source}] 获取到 {symbol} 现价: {price}")