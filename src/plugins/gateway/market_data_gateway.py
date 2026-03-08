import logging
import asyncio
import time
from typing import Dict, Any

from src.core.event_bus import EventBus
from src.core.models import (
    SubscribeRequestEvent, 
    HistoryDataRequestEvent, 
    MarketHistoryEvent
)
from src.core.ports import IStreamingProvider, IHistoricalProvider, INewsProvider, IPlugin

logger = logging.getLogger("MarketGateway")

class MarketDataGateway:
    """
    量化帝国中枢神经：统一市场数据路由网关。
    职责：拦截策略的数据请求，动态路由给底层的 Provider，并将结果统管投递。
    """
    def __init__(self, event_bus: EventBus, context: Any):
        self.event_bus = event_bus
        self.context = context
        
        # 📌 兵营：按协议能力分类管理底层 Provider
        self.streaming_providers: Dict[str, IStreamingProvider] = {}
        self.historical_providers: Dict[str, IHistoricalProvider] = {}
        self.news_providers: Dict[str, INewsProvider] = {}

    async def startup(self):
        logger.info("🌌 行情路由网关 (MarketDataGateway) 正在接管系统请求流...")
        
        # =========================================================
        # 🌟 终极架构魔法：基于鸭子类型 (Duck Typing) 的运行时自发现！
        # =========================================================
        for name, plugin in self.context.plugins.items():
            # 跳过自己
            if plugin is self: 
                continue
                
            if isinstance(plugin, IStreamingProvider):
                self.streaming_providers[name] = plugin
                logger.info(f"🔌 [网关招募] 捕获实时行情源: {name}")
                
            elif isinstance(plugin, IHistoricalProvider):
                self.historical_providers[name] = plugin
                logger.info(f"🔌 [网关招募] 捕获历史数据源: {name}")
                
            elif isinstance(plugin, INewsProvider):
                self.news_providers[name] = plugin
                logger.info(f"🔌 [网关招募] 捕获资讯雷达源: {name}")
        # =========================================================
        
        # 🚨 核心职责：监听策略发出的“拉取”和“订阅”请求
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        self.event_bus.subscribe(HistoryDataRequestEvent, self.on_history_request)

    async def shutdown(self):
        logger.info("🌌 行情路由网关已休眠。")

    # ==========================================
    # 🚦 第一引擎：实时订阅路由 (Push 模型调度)
    # ==========================================
    async def on_subscribe_request(self, event: SubscribeRequestEvent):
        """处理策略的实盘订阅请求，并向下分发"""
        symbols = event.symbols
        logger.info(f"🚦 [网关路由] 收到实盘监控请求: {symbols} (来源: {event.source_plugin})")

        # 1. 唤醒行情源 (如 FutuStreamProvider) 去监听 Tick
        for name, provider in self.streaming_providers.items():
            # 💡 架构进阶：这里可以根据前缀路由。例如 if "HK." in symbol: 给富途
            # 目前我们采取“广播模式”，让 Provider 自己决定是否吃下这个标的
            asyncio.create_task(provider.subscribe(symbols))

        # 2. 唤醒资讯源 (如 AKShareNewsProvider) 去监听新闻
        for name, provider in self.news_providers.items():
            # 假设你的 INewsProvider 定义了 subscribe_news 协议
            if hasattr(provider, "subscribe_news"):
                asyncio.create_task(provider.subscribe_news(symbols))

    # ==========================================
    # 🗄️ 第二引擎：历史数据路由 (Pull 转 Push 模型)
    # ==========================================
    async def on_history_request(self, event: HistoryDataRequestEvent):
        """处理策略冷启动请求，去数据库或外部拉历史，然后砸回总线"""
        logger.info(f"🚦 [网关路由] 收到历史补齐请求: {event.symbol} (Timeframe: {event.timeframe})")

        if not self.historical_providers:
            logger.error("❌ 致命缺陷：网关中未挂载任何 Historical Provider！策略将处于盲飞状态。")
            return

        # 简单路由策略：这里默认取第一个挂载的历史数据源（如 Yahoo Finance 或 本地 SQLite）
        provider_name, provider = list(self.historical_providers.items())[0]

        try:
            # 1. 触发底层 Provider 的 I/O 拉取动作
            historical_data = await provider.fetch_history(
                symbol=event.symbol, 
                timeframe=event.timeframe, 
                limit=event.limit
            )

            if historical_data:
                # 2. 将拉取到的原生字典 List，封装成标准运钞车 MarketHistoryEvent
                history_event = MarketHistoryEvent(
                    event_id=f"HIST_ROUTED_{event.symbol}_{int(time.time()*1000)}",
                    source_plugin="MarketDataGateway",
                    symbol=event.symbol,
                    timeframe=event.timeframe,
                    data=historical_data
                )
                # 3. 投递回总线，策略的 FeatureEngine 收到后瞬间热机完毕！
                self.event_bus.publish(history_event)
                logger.debug(f"📦 [网关投递] 已将 {event.symbol} 的历史 K 线投喂至总线。")
            else:
                logger.warning(f"⚠️ {provider_name} 返回了空的历史数据 ({event.symbol})")

        except Exception as e:
            logger.error(f"❌ 历史数据路由获取彻底失败 ({event.symbol}): {e}")