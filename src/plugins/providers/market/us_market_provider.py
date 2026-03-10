import os
import logging
import asyncio
from typing import List
from dotenv import load_dotenv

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
    美股高可用行情网关
    架构：Finnhub WS (实时) -> AkShare REST (准实时) -> YFinance (最终兜底)
    """
    def on_init(self):
        self.finnhub_key = os.getenv("FINNHUB_API_KEY", "")
        self.config = self.context.config.get("plugin_configs", {}).get("USMarketProvider", {})
        self.poll_interval = self.config.get("poll_interval", 10)
        
        self.running = False
        self.subscribed_symbols: List[str] = []
        self.finnhub_client = None
        
        # # 实例化 Finnhub 客户端，并绑定数据回调
        # self.finnhub_client = FinnhubWSClient(
        #     api_key=self.finnhub_key,
        #     on_message_callback=self._on_finnhub_message
        # )

    async def startup(self) -> None:
        self.running = True
        logger.info(f"🚀 US Market Provider 启动 | 降级轮询间隔: {self.poll_interval}s")
        
        # 订阅内部系统的监听请求
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        
        # # 启动双擎：主引擎 (WS) + 兜底引擎 (REST)
        # if self.finnhub_key:
        #     asyncio.create_task(self.finnhub_client.connect_and_run())
        # else:
        #     logger.warning("⚠️ 未配置 FINNHUB_API_KEY，系统将直接降级为全轮询模式。")
            
        # asyncio.create_task(self._polling_fallback_engine())

    async def shutdown(self) -> None:
        self.running = False
        # if self.finnhub_client:
        #     self.finnhub_client.close()
        logger.info("🛑 US Market Provider 已关闭")

    async def on_subscribe_request(self, event: SubscribeRequestEvent) -> None:
        """接收系统发出的订阅请求"""
        # 过滤出美股标的 (带有 US. 前缀，或者没有前缀的默认美股)
        us_symbols = [sym for sym in event.symbols if sym.startswith("US.") or "." not in sym]
        if not us_symbols:
            return
            
        self.subscribed_symbols = list(set(self.subscribed_symbols + us_symbols))
        
        # 通知 WS 客户端加订
        # if self.finnhub_client:
        #     await self.finnhub_client.subscribe(us_symbols)
            
        logger.info(f"📡 美股网关已接收监控清单: {us_symbols}")# 激活双引擎
        
        asyncio.create_task(self._finnhub_engine())
        asyncio.create_task(self._polling_fallback_engine())
        
    # ==========================================
    # 🌊 第一道防线：Finnhub WebSocket 实时流
    # ==========================================
    async def _finnhub_engine(self):
        if not self.finnhub_key:
            logger.warning("⚠️ 未配置 Finnhub API Key，实时流引擎将不可用。")
            return

        self.finnhub_client = FinnhubWSClient(
            api_key=self.finnhub_key, 
            on_message_callback=self._on_finnhub_tick
        )
        # 内部自带指数退避重连机制
        await self.finnhub_client.connect_and_run(self.subscribed_symbols)

    # ==========================================
    # 🌊 第一道防线：Finnhub WebSocket 实时流
    # ==========================================
    async def _on_finnhub_tick(self, raw_data: dict):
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
    # 🛡️ 第二/三道防线：REST 瀑布式降级轮询
    # ==========================================
    async def _polling_fallback_engine(self):
        """降级引擎：一旦发现 WS 断开，立刻接管数据获取"""
        last_state = False
        
        while self.running:
            try:  # 🛡️ 核心修复：给整个循环穿上防弹衣，绝不静默死亡！
                # 检查实时流健康度
                current_state = self.finnhub_client.is_connected if self.finnhub_client else False
                
                # 状态播报
                if last_state != current_state:
                    if not current_state:
                        logger.warning("🔄 [防线降级] WebSocket 流失效，激活 AkShare/YF 轮询兜底！")
                    else:
                        logger.info("🌊 [防线升级] WebSocket 恢复，轮询引擎自动休眠。")
                last_state = current_state

                # 如果流式已断，执行轮询
                if not current_state and self.subscribed_symbols:
                    await self._execute_waterfall_polling()
                    
            except Exception as e:
                logger.error(f"❌ 美股兜底轮询引擎遭遇冲击，抵挡成功: {e}", exc_info=True)
            finally:
                # 无论发生什么天灾人祸，5秒后重新开始扫描！
                await asyncio.sleep(self.poll_interval)
            
    async def _execute_waterfall_polling(self):
        """三级跳瀑布：AkShare -> YFinance"""
        current_ts = self.context.now_ts
        final_entities = []

        # # 1. 尝试 AkShare (美股全场快照)
        # # 优点：快、免 Key。缺点：延迟 1-3 秒。
        # ak_df = await AkShareUSClient.fetch_us_spot()
        # # 🌟 加上这句窥探日志，看看东方财富传回的代码到底长什么样！
        # if not ak_df.empty and '代码' in ak_df.columns:
        #     logger.debug(f"🔍 [暗号窥探] AkShare 前5个代码长这样: {ak_df['代码'].head().tolist()}")
        # ak_entities = USMarketParser.parse_akshare_us(ak_df, self.subscribed_symbols, current_ts)
        
        # found_symbols = {e.symbol for e in ak_entities}
        # final_entities.extend(ak_entities)

        # 2. 对 AkShare 没捞着的股票，启动 YFinance 补齐
        # missing_symbols = [s for s in self.subscribed_symbols if s not in found_symbols]
        missing_symbols = self.subscribed_symbols
        for sym in missing_symbols:
            # 使用雅虎财经快速信息接口
            yf_info = await YFinanceRestClient.fetch_fast_info(sym)
            yf_ent = USMarketParser.parse_yfinance_rest(sym, yf_info, current_ts)
            if yf_ent:
                final_entities.append(yf_ent)

        # 3. 统一推向事件总线
        for entity in final_entities:
            self.event_bus.publish(TickEvent(
                timestamp=current_ts,
                source_plugin="USMarketProvider",
                entity=entity
            ))
            logger.debug(f"🛡️ [{entity.engine}] 兜底行情点火: {entity.symbol} @ {entity.price}")