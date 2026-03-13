import logging
import asyncio
from typing import List, Optional

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus
from src.plugins.providers.market.parsers.hk_market_parser import HKMarketParser
from src.plugins.providers.market.clients.futu_lv2_client import FutuLV2Client

logger = logging.getLogger("FutuProvider")

class FutuMarketProvider(BaseComponent):
    """
    Futu 港美股高速 LV2 行情源 (v3.1 退进机制自愈版)
    专精领域: 港股 (HK) 主力推流，美股 (US) 备用推流
    修复特性：
    1. 引入 _engine_task 状态锁，彻底解决并发风暴。
    2. 剥离同步阻塞操作，利用 asyncio.to_thread 防止主事件循环卡死。
    3. 修复退订时意外关闭全局通道的致命 Bug。
    4. 🌟 新增退进机制 (Quiet Retry)：在异常断线重连期间保持 ERROR 静默，防止打断 YFinance 的接管兜底。
    """
    plugin_id = "FutuMarketProvider" 

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("FutuMarketProvider", {})
        self.futu_host = config.get("futu_host", "127.0.0.1")
        self.futu_port = config.get("futu_port", 11111)
        self.subscribed_symbols = set()
        self.futu_client = None
        self.running = False
        self._engine_task = None 

    async def startup(self):
        self.running = True
        logger.info("📡 Futu 统一行情引擎组件已加载。")
        
        # 🌟 修复：启动时立即向网关宣告自己处于待命状态
        # 否则网关可能在扫描时因为拿不到初始状态而跳过此节点
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, 
            source_plugin=self.plugin_id,
            provider_name=self.plugin_id, 
            status=ConnectionStatus.DISCONNECTED,
            message="Initializing Engine..."
        ))
        
        # 🌟 增加明确的进入判定与日志，确保开发者能看到任务点火过程
        if not self._engine_task or self._engine_task.done():
            logger.info("⚙️ [Futu] 正在点火后台守护协程...")
            self._engine_task = asyncio.create_task(self._futu_streaming_engine())

    async def shutdown(self):
        self.running = False
        if self._engine_task and not self._engine_task.done():
            self._engine_task.cancel()
        if self.futu_client:
            self.futu_client.close()
        logger.info("🔌 Futu 引擎已断开。")

    # ==========================================
    # 🌊 动态挂载与卸载
    # ==========================================
    async def subscribe(self, symbols: List[str]):
        if not symbols: return
        self.subscribed_symbols.update(symbols)
        logger.info(f"📤 [Futu 挂载] 新增监控: {symbols} | 当前总数: {len(self.subscribed_symbols)}")

        if self.futu_client and getattr(self.futu_client, 'is_connected', False):
            await asyncio.to_thread(self.futu_client.subscribe, list(symbols))

    async def unsubscribe(self, symbols: List[str]):
        if not symbols: return
        self.subscribed_symbols.difference_update(symbols)
        logger.info(f"📥 [Futu 卸载] 移除监控: {symbols} | 剩余总数: {len(self.subscribed_symbols)}")
        
        if self.futu_client and getattr(self.futu_client, 'is_connected', False):
            if hasattr(self.futu_client, "unsubscribe"):
                await asyncio.to_thread(self.futu_client.unsubscribe, list(symbols))

    # ==========================================
    # ⚡ 核心推流与事件转发
    # ==========================================
    def _on_futu_tick_received(self, symbol: str, price: float, volume: int, real_timestamp: Optional[float] = None):
        """
        接收底层传来的 Tick 数据。
        :param real_timestamp: 底层解析出的真实交易时间戳。若为空，则降级使用系统当前时间。
        """
        # 优先使用真实时间，没有则用系统时间兜底
        target_timestamp = real_timestamp if real_timestamp is not None else self.context.now_ts
        entity = HKMarketParser.parse_futu_tick(symbol, price, volume, target_timestamp)
        entity.engine = "FutuOpenD"
        self.event_bus.publish(TickEvent(
            timestamp=self.context.now_ts,
            source_plugin=self.plugin_id,
            entity=entity
        ))

    async def _futu_streaming_engine(self):
        retry_count = 0
        base_delay, max_delay = 5, 120
        is_in_error_state = False  # 🌟 新增：静默重连状态锁

        while self.running:
            # 如果网关还没下发任何监控标的，挂起休眠
            # if not self.subscribed_symbols:
            #     await asyncio.sleep(1)
            #     continue

            # 🌟 退进机制核心：如果已经在 ERROR 状态（静默重连中），就不再对外广播 CONNECTING
            # 防止路由网关误以为节点已恢复，从而错误地把流量切回来，打断 YFinance 的兜底
            if not is_in_error_state:
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                    provider_name=self.plugin_id, status=ConnectionStatus.CONNECTING
                ))
            else:
                logger.debug("🔄 Futu 正在静默尝试重连，保持 ERROR 状态以让出主路由权...")
           
           
            try:
                self.futu_client = FutuLV2Client(self.futu_host, self.futu_port, self._on_futu_tick_received)
                
                success = await asyncio.to_thread(
                    self.futu_client.connect_and_subscribe, 
                    list(self.subscribed_symbols)
                )
                
                if success:
                    retry_count = 0
                    is_in_error_state = False # 重连成功，解除静默状态
                    self.event_bus.publish(ProviderStatusEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                        provider_name=self.plugin_id, status=ConnectionStatus.CONNECTED
                    ))
                    logger.info("✅ Futu 物理连接已就绪，状态置为 [CONNECTED]。")
                    
                    # 维持心跳监控
                    while self.running and getattr(self.futu_client, 'is_connected', False):
                        await asyncio.sleep(1)
                else:
                    logger.error("❌ Futu 物理连接尝试失败。")
                        
            except Exception as e:
                logger.error(f"💥 Futu 守护引擎崩溃: {e}")
                    
            if self.running:
                # 无论之前是什么状态，只要断开/失败，立刻进入 ERROR 状态并让出路由
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                    provider_name=self.plugin_id, status=ConnectionStatus.ERROR
                ))
                is_in_error_state = True
                
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.warning(f"⏳ Futu 异常脱机，{delay} 秒后重试 (已触发退进机制，备用通道现已完全接管)...")
                
                if self.futu_client:
                    self.futu_client.close()
                await asyncio.sleep(delay)
                retry_count += 1