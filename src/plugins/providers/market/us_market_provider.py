import os
import logging
import asyncio
from dotenv import load_dotenv

from src.core.component import BaseComponent
from src.core.models import SubscribeRequestEvent, TickEvent
from src.plugins.providers.market.clients.finnhub_ws_client import FinnhubWSClient
from src.plugins.providers.market.clients.yfinance_rest_client import YFinanceRestClient
from src.plugins.providers.market.parsers.us_market_parser import USMarketParser

load_dotenv(override=True)
logger = logging.getLogger("USMarketProvider")

class USMarketProvider(BaseComponent):
    """
    美股高可用行情网关
    架构：优先 Finnhub WebSocket (流式)，无缝降级 YFinance REST (轮询)。
    """
    def on_init(self):
        self.finnhub_key = os.getenv("FINNHUB_API_KEY", "")
        self.config = self.context.config.get("plugin_configs", {}).get("USMarketProvider", {})
        self.poll_interval = self.config.get("poll_interval", 10)
        
        self.running = False
        self.subscribed_symbols = set()
        
        # 实例化 Finnhub 客户端，并绑定数据回调
        self.finnhub_client = FinnhubWSClient(
            api_key=self.finnhub_key,
            on_message_callback=self._on_finnhub_message
        )

    async def startup(self) -> None:
        self.running = True
        logger.info(f"🚀 US Market Provider 启动 | 降级轮询间隔: {self.poll_interval}s")
        
        # 订阅内部系统的监听请求
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        
        # 启动双擎：主引擎 (WS) + 兜底引擎 (REST)
        if self.finnhub_key:
            asyncio.create_task(self.finnhub_client.connect_and_run())
        else:
            logger.warning("⚠️ 未配置 FINNHUB_API_KEY，系统将直接降级为全轮询模式。")
            
        asyncio.create_task(self._polling_fallback_engine())

    async def shutdown(self) -> None:
        self.running = False
        logger.info("🛑 US Market Provider 已关闭")

    async def on_subscribe_request(self, event: SubscribeRequestEvent) -> None:
        """接收系统发出的订阅请求"""
        # 过滤出美股标的 (带有 US. 前缀，或者没有前缀的默认美股)
        us_symbols = [sym for sym in event.symbols if sym.startswith("US.") or "." not in sym]
        if not us_symbols:
            return
            
        self.subscribed_symbols.update(us_symbols)
        
        # 通知 WS 客户端加订
        if self.finnhub_client:
            await self.finnhub_client.subscribe(us_symbols)
            
        logger.info(f"📡 美股网关已接收监控清单: {us_symbols}")

    # ==========================================
    # 🌊 链路 1：WebSocket 数据回调处理
    # ==========================================
    async def _on_finnhub_message(self, raw_data: dict):
        """当 Finnhub 客户端收到数据时触发"""
        # 调用 Parser 纯函数清洗数据
        entities = USMarketParser.parse_finnhub_ws(raw_data, self.context.now_ts)
        
        for entity in entities:
            # 组装标准事件并上总线
            event = TickEvent(
                timestamp=self.context.now_ts,
                source_plugin="USMarketProvider",
                entity=entity
            )
            self.event_bus.publish(event)
            # 屏蔽高频日志，只在 debug 模式输出
            logger.debug(f"🌊 [Finnhub 流] {entity.symbol} @ {entity.price}")

    # ==========================================
    # 🛡️ 链路 2：REST 瀑布轮询兜底
    # ==========================================
    async def _polling_fallback_engine(self):
        """降级引擎：一旦发现 WS 断开，立刻接管数据获取"""
        last_state = self.finnhub_client.is_connected
        
        while self.running:
            current_state = self.finnhub_client.is_connected
            
            # 状态播报
            if last_state != current_state:
                if not current_state:
                    logger.warning("🔄 [防线降级] WebSocket 流式引擎失效，已激活 YFinance 轮询兜底！")
                else:
                    logger.info("🌊 [防线升级] WebSocket 恢复，轮询引擎自动休眠。")
            last_state = current_state

            # 如果流式已断，执行轮询
            if not current_state and self.subscribed_symbols:
                tasks = [self._fetch_and_publish_yfinance(sym) for sym in self.subscribed_symbols]
                await asyncio.gather(*tasks)
                
            await asyncio.sleep(self.poll_interval)

    async def _fetch_and_publish_yfinance(self, symbol: str):
        """调用 YFinance 客户端，清洗并发布"""
        fast_info = await YFinanceRestClient.fetch_fast_info(symbol)
        if fast_info:
            entity = USMarketParser.parse_yfinance_rest(symbol, fast_info, self.context.now_ts)
            if entity:
                event = TickEvent(
                    timestamp=self.context.now_ts,
                    source_plugin="USMarketProvider",
                    entity=entity
                )
                self.event_bus.publish(event)
                logger.info(f"🛡️ [YFinance 兜底] {entity.symbol} @ {entity.price}")