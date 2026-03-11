from datetime import datetime, time
import os
import logging
import asyncio
from typing import List
from dotenv import load_dotenv
import pytz

from src.plugins.providers.market.clients.akshare_us_client import AkShareUSClient
from src.core.component import BaseComponent
from src.core.models import SubscribeRequestEvent, TickEvent
from src.plugins.providers.market.clients.finnhub_ws_client import FinnhubWSClient
from src.plugins.providers.market.clients.yfinance_rest_client import YFinanceRestClient
from src.plugins.providers.market.parsers.us_market_parser import USMarketParser

load_dotenv(override=True)
logger = logging.getLogger("USMarketProvider")

class USMarketProvider(BaseComponent):
    """
    美股高可用行情网关 (自带时区节律器)
    架构：Finnhub WS (实时) -> YFinance (兜底)
    """
    def on_init(self):
        self.finnhub_key = os.getenv("FINNHUB_API_KEY", "")
        self.config = self.context.config.get("plugin_configs", {}).get("USMarketProvider", {})
        self.poll_interval = self.config.get("poll_interval", 10)
        
        self.running = False
        self.subscribed_symbols: List[str] = []
        self.finnhub_client = None
        
        # 用于管控 WS 协程的钩子
        self.ws_task = None

    async def startup(self) -> None:
        self.running = True
        logger.info(f"🚀 US Market Provider 启动 | 降级轮询间隔: {self.poll_interval}s")
        
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        
        # 🌟 启动双引擎监督器 (Supervisor)
        asyncio.create_task(self._finnhub_supervisor())
        asyncio.create_task(self._polling_fallback_engine())

    async def shutdown(self) -> None:
        self.running = False
        # 拔掉 WS 协程的电源
        if self.ws_task and not self.ws_task.done():
            self.ws_task.cancel()
        logger.info("🛑 US Market Provider 已安全关闭")

    async def on_subscribe_request(self, event: SubscribeRequestEvent) -> None:
        us_symbols = [sym for sym in event.symbols if sym.startswith("US.") or "." not in sym]
        if not us_symbols:
            return
            
        self.subscribed_symbols = list(set(self.subscribed_symbols + us_symbols))
        logger.info(f"📡 美股网关已接收监控清单: {us_symbols}")
        
    # ==========================================
    # ⏱️ 纽约时区节律器核心
    # ==========================================
    def _is_us_market_open(self) -> bool:
        """精准判断美股是否在交易时间段 (纽约时间 周一至周五 09:30-16:00)"""
        ny_tz = pytz.timezone('America/New_York')
        ny_time = datetime.now(ny_tz)
        
        # 1. 过滤周末 (5=Saturday, 6=Sunday)
        if ny_time.weekday() > 4:
            return False
            
        # 2. 过滤非交易时段 (9:30 AM - 4:00 PM)
        open_time = time(9, 30)
        close_time = time(16, 0)
        
        return open_time <= ny_time.time() <= close_time

    # ==========================================
    # 🌊 第一道防线：Finnhub WebSocket 智能调度器
    # ==========================================
    async def _finnhub_supervisor(self):
        """带有时区管制的 Finnhub 引擎：闭市断网，开市直连"""
        if not self.finnhub_key:
            logger.warning("⚠️ 未配置 Finnhub API Key，实时流引擎将不可用。")
            return

        self.finnhub_client = FinnhubWSClient(
            api_key=self.finnhub_key, 
            on_message_callback=self._on_finnhub_tick
        )
        
        market_was_open = None
        
        while self.running:
            if self._is_us_market_open():
                if market_was_open is not True:
                    logger.info("▶️ [时间管制] 纽约早晨 9:30，Finnhub 实时流引擎点火！")
                    market_was_open = True
                
                # 如果协程没跑，拉起 WS 连接
                if self.ws_task is None or self.ws_task.done():
                    if self.subscribed_symbols:
                        self.ws_task = asyncio.create_task(self.finnhub_client.connect_and_run(self.subscribed_symbols))
                
                await asyncio.sleep(5)
            else:
                if market_was_open is not False:
                    logger.info("⏸️ [时间管制] 纽约夜幕降临，Finnhub 实时流切断并进入休眠...")
                    market_was_open = False
                
                # 🌟 核心控制：如果在非交易时间，强行干掉 WS 任务，释放 Socket！
                if self.ws_task and not self.ws_task.done():
                    self.ws_task.cancel()
                    try:
                        await self.ws_task
                    except asyncio.CancelledError:
                        pass
                        
                # 闭市期间，深度休眠 60 秒查一次表
                await asyncio.sleep(60)

    async def _on_finnhub_tick(self, raw_data: dict):
        entities = USMarketParser.parse_finnhub_ws(raw_data, self.context.now_ts)
        for entity in entities:
            event = TickEvent(
                timestamp=self.context.now_ts,
                source_plugin="USMarketProvider",
                entity=entity
            )
            self.event_bus.publish(event)
            logger.debug(f"🌊 [Finnhub 流] {entity.symbol} @ {entity.price}")

    # ==========================================
    # 🛡️ 第二/三道防线：REST 瀑布式降级轮询
    # ==========================================
    async def _polling_fallback_engine(self):
        """带有时区管制的智能降级引擎"""
        last_state = False
        market_was_open = None 
        
        while self.running:
            # 🌟 第一重拦截：时区休眠
            if not self._is_us_market_open():
                if market_was_open is not False:
                    logger.info("⏸️ [时间管制] 纽约夜幕降临，美股轮询引擎进入休眠模式...")
                    market_was_open = False
                await asyncio.sleep(60)
                continue
                
            if market_was_open is not True:
                logger.info("▶️ [时间管制] 纽约早晨 9:30，美股轮询引擎待命！")
                market_was_open = True

            # 🌟 第二重拦截：WS健康度检查 (如果开盘且 WS 正常，就不轮询)
            try: 
                current_state = self.finnhub_client.is_connected if self.finnhub_client else False
                
                if last_state != current_state:
                    if not current_state:
                        logger.warning("🔄 [防线降级] WebSocket 流失效，激活 YFinance 轮询兜底！")
                    else:
                        logger.info("🌊 [防线升级] WebSocket 恢复，轮询引擎自动休眠。")
                last_state = current_state

                # 如果流式已断，且有订阅，执行轮询
                if not current_state and self.subscribed_symbols:
                    await self._execute_waterfall_polling()
                    
            except Exception as e:
                logger.error(f"❌ 美股兜底轮询引擎遭遇冲击: {e}", exc_info=True)
            finally:
                await asyncio.sleep(self.poll_interval)
            
    async def _execute_waterfall_polling(self):
        current_ts = self.context.now_ts
        final_entities = []

        for sym in self.subscribed_symbols:
            yf_info = await YFinanceRestClient.fetch_fast_info(sym)
            yf_ent = USMarketParser.parse_yfinance_rest(sym, yf_info, current_ts)
            if yf_ent:
                final_entities.append(yf_ent)

        for entity in final_entities:
            self.event_bus.publish(TickEvent(
                timestamp=current_ts,
                source_plugin="USMarketProvider",
                entity=entity
            ))
            logger.debug(f"🛡️ [{entity.engine}] 兜底行情点火: {entity.symbol} @ {entity.price}")