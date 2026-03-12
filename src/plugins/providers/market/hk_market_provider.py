import logging
import asyncio
from typing import List

from src.plugins.domain_events import SubscribeRequestEvent
from src.core.component import BaseComponent
from src.core.models import TickEvent 
from src.plugins.providers.market.parsers.hk_market_parser import HKMarketParser
from src.plugins.providers.market.clients.futu_lv2_client import FutuLV2Client
from src.plugins.providers.market.clients.hk_rest_clients import AKShareHKClient, YFinanceHKClient

logger = logging.getLogger("HKMarketProvider")

class HKMarketProvider(BaseComponent):
    """
    港股高可用行情网关
    架构：优先富途 OpenD (流式)，无缝降级 AKShare -> YFinance (轮询)。
    """
    def on_init(self) -> None:
        self.config = self.context.config.get("plugin_configs", {}).get("HKMarketProvider", {})
        self.futu_host = self.config.get("futu_host", "127.0.0.1")
        self.futu_port = self.config.get("futu_port", 11111)
        self.poll_interval = self.config.get("poll_interval", 3.0)
        
        self.running = False
        self.subscribed_symbols: List[str] = []
        self.futu_client = None

    async def startup(self):
        self.running = True
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        logger.info("🚀 HK Market Provider 启动，等待订阅指令...")

    async def shutdown(self):
        self.running = False
        if self.futu_client:
            self.futu_client.close()
        logger.info("🔌 港股行情网关已关闭。")

    async def on_subscribe_request(self, event: SubscribeRequestEvent) -> None:
        """动态接收系统的订阅请求"""
        hk_symbols = [sym for sym in event.symbols if sym.startswith("HK.")]
        if not hk_symbols:
            return
            
        # 去重追加
        self.subscribed_symbols = list(set(self.subscribed_symbols + hk_symbols))
        logger.info(f"📡 港股网关已接收监控清单: {self.subscribed_symbols}")
        
        # 激活双引擎
        asyncio.create_task(self._futu_streaming_engine())
        asyncio.create_task(self._polling_fallback_engine())

    # ==========================================
    # 🌊 链路 1：富途流式回调处理 (供 Client 回调)
    # ==========================================
    def _on_futu_tick_received(self, symbol: str, price: float, volume: int):
        """同步回调函数：接收 FutuClient 的碎数据，清洗并发布"""
        entity = HKMarketParser.parse_futu_tick(symbol, price, volume, self.context.now_ts)
        event = TickEvent(
            timestamp=self.context.now_ts,
            source_plugin="HKMarketProvider",
            entity=entity
        )
        self.event_bus.publish(event)
        # logger.debug(f"🌊 [Futu 流] {entity.symbol} @ {entity.price}")

    async def _futu_streaming_engine(self):
        """主引擎：管理连接与退避重试"""
        retry_count = 0
        base_delay, max_delay = 5, 120
        
        # 实例化客户端并挂载同步回调
        self.futu_client = FutuLV2Client(self.futu_host, self.futu_port, self._on_futu_tick_received)

        while self.running:
            success = self.futu_client.connect_and_subscribe(self.subscribed_symbols)
            
            if success:
                retry_count = 0
                # 挂起维持心跳，直到连接断开
                while self.running and self.futu_client.is_connected:
                    await asyncio.sleep(1)
                    
            # 走到这里说明连接失败或断开了
            if self.running:
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.warning(f"⏳ 退避策略激活，{delay} 秒后尝试第 {retry_count + 1} 次重连富途...")
                await asyncio.sleep(delay)
                retry_count += 1

    # ==========================================
    # 🛡️ 链路 2：REST 瀑布兜底处理
    # ==========================================
    async def _polling_fallback_engine(self):
        last_state = False
        
        while self.running:
            current_state = self.futu_client.is_connected if self.futu_client else False
            
            if last_state != current_state:
                if not current_state:
                    logger.warning("🔄 [防线降级] 富途流失效，激活 AKShare/YF 轮询兜底！")
                else:
                    logger.info("🌊 [防线升级] 富途流恢复，轮询引擎自动休眠。")
            last_state = current_state

            if not current_state and self.subscribed_symbols:
                await self._execute_waterfall_polling()
                
            await asyncio.sleep(self.poll_interval)

    async def _execute_waterfall_polling(self):
        """执行瀑布流：AKShare 优先，YFinance 垫底"""
        ak_data = await AKShareHKClient.fetch_spot_em()
        
        # 洗出成功的实体列表
        entities = HKMarketParser.parse_akshare_rest(ak_data, self.subscribed_symbols, self.context.now_ts)
        
        # 检查哪些标的在 AKShare 里没找到
        found_symbols = {e.symbol for e in entities}
        missing_symbols = [sym for sym in self.subscribed_symbols if sym not in found_symbols]
        
        # 没找到的用 YFinance 兜底
        for sym in missing_symbols:
            yf_data = await YFinanceHKClient.fetch_history(sym)
            yf_ent = HKMarketParser.parse_yfinance_rest(sym, yf_data, self.context.now_ts)
            if yf_ent:
                entities.append(yf_ent)
                
        # 统一上总线
        for entity in entities:
            self.event_bus.publish(TickEvent(
                timestamp=self.context.now_ts,
                source_plugin="HKMarketProvider",
                entity=entity
            ))
            logger.info(f"🛡️ [{entity.engine}] 兜底数据: {entity.symbol} @ {entity.price}")