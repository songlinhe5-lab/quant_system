import logging
import asyncio
from typing import Dict, Any, List, Set

from src.core.event_bus import EventBus
from src.core.component import BaseComponent

from src.core.models import ProviderStatusEvent, ConnectionStatus
from src.plugins.domain_events import (
    SubscribeRequestEvent, 
    HistoryDataRequestEvent, 
    MarketHistoryEvent
)
from src.plugins.domain_ports import IStreamingProvider, IHistoricalProvider, INewsProvider

logger = logging.getLogger("MarketGateway")

class MarketDataGateway(BaseComponent):
    """
    量化帝国中枢神经：统一市场数据路由网关 (v6.0 分市场弹性路由版)
    特性：
    1. 市场隔离路由 (Market-Aware Routing)：根据标的后缀(US/HK)匹配不同的首选供应商集群。
    2. 细粒度流量调拨：某供应商宕机时，仅将其名下的标的无缝转交备选节点，不影响全盘。
    """
    def on_init(self) -> None:
        self.streaming_providers: Dict[str, IStreamingProvider] = {}
        self.historical_providers: Dict[str, IHistoricalProvider] = {}
        self.news_providers: Dict[str, INewsProvider] = {}

        # ---------------------------------------------------
        # 🛡️ 智能路由矩阵 (Routing Matrix)
        # ---------------------------------------------------
        # 记录全系统希望监听的所有标的
        self.active_symbols: Set[str] = set()
        
        # 记录各节点实时健康状态
        self.provider_statuses: Dict[str, ConnectionStatus] = {}
        
        # 记录各节点当前被分配了哪些标的 (用于差异化下发指令)
        self.provider_allocations: Dict[str, Set[str]] = {}

        # 分市场兵力编排 (按顺位降级)
        self.routing_rules = {
            "US": ["FinnhubMarketProvider", "YFinanceMarketProvider"],
            "HK": ["FutuMarketProvider", "YFinanceMarketProvider"],
            "CRYPTO": ["BinanceMarketProvider"] # 预留
        }

    async def startup(self):
        logger.info("🌌 行情路由网关 (MarketDataGateway v6.0) 接管请求流，启动智能路由矩阵...")
        
        if not getattr(self.context, "plugins", None):
            logger.error("❌ 致命缺陷：self.context.plugins 为空！")
            return

        for name, plugin in self.context.plugins.items():
            if plugin is self: continue
                
            if isinstance(plugin, IHistoricalProvider):
                self.historical_providers[name] = plugin
                logger.info(f"🔌 [网关编队] 挂载历史源节点: {name}")
                
            if isinstance(plugin, IStreamingProvider):
                self.streaming_providers[name] = plugin
                self.provider_allocations[name] = set()
                # 初始假设它是可用的，直到它主动抛出 ERROR
                self.provider_statuses[name] = ConnectionStatus.DISCONNECTED 
                logger.info(f"🔌 [网关编队] 挂载流式源节点: {name}")
                
            if isinstance(plugin, INewsProvider):
                self.news_providers[name] = plugin
                logger.info(f"🔌 [网关编队] 挂载舆情源节点: {name}")
        
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        self.event_bus.subscribe(HistoryDataRequestEvent, self.on_history_request)
        self.event_bus.subscribe(ProviderStatusEvent, self.on_provider_status)

    async def shutdown(self):
        logger.info("🌌 行情路由网关已休眠。")

    # ==========================================
    # 🚦 核心控制流：流量接管与再平衡
    # ==========================================
    async def on_subscribe_request(self, event: SubscribeRequestEvent):
        """外部系统申请监控新标的"""
        logger.info(f"🚦 [网关路由] 接收实盘监控清单: {event.symbols}")
        self.active_symbols.update(event.symbols)
        
        # 触发一次全盘流量再平衡
        await self._rebalance_routing()

        # 资讯源采取全量广播，不需要高可用备机逻辑
        for provider in self.news_providers.values():
            asyncio.create_task(provider.subscribe_news(list(event.symbols)))

    async def on_provider_status(self, event: ProviderStatusEvent):
        """底层引擎心跳监控，触发动态容灾/抢占"""
        name = event.provider_name
        new_status = event.status
        
        if name not in self.streaming_providers: return
       
        old_status = self.provider_statuses.get(name)
        self.provider_statuses[name] = new_status
        
        # 状态发生关键实质性变化时，触发流量再平衡
        if old_status != new_status:
            if new_status == ConnectionStatus.ERROR:
                logger.warning(f"🚨 [防线击穿] 节点 {name} 报告异常宕机！网关正在执行流量剥离与降级转置...")
                await self._rebalance_routing()
            elif new_status == ConnectionStatus.CONNECTED and old_status in [ConnectionStatus.ERROR, ConnectionStatus.DISCONNECTED]:
                logger.info(f"🛡️ [防线恢复] 节点 {name} 重新上线，参与高优流量抢占计算...")
                await self._rebalance_routing()

    async def _rebalance_routing(self):
        """
        中枢核心大脑：计算每个引擎当前应该承载哪些标的。
        完美处理各种边界：新增标的、引擎宕机降级、引擎恢复回滚。
        """
        new_allocations = {name: set() for name in self.streaming_providers.keys()}
        
        # 1. 逐个标的进行市场路由裁决
        for symbol in self.active_symbols:
            market = symbol.split(".")[0] if "." in symbol else "US"
            # 拿到该市场的兵力顺位表，如果没配置，默认当美股处理
            priority_list = self.routing_rules.get(market, self.routing_rules.get("US", []))
            
            assigned = False
            for p_name in priority_list:
                # 检查该节点是否在编
                if p_name not in self.streaming_providers:
                    continue
                    
                status = self.provider_statuses.get(p_name, ConnectionStatus.DISCONNECTED)
                
                # 只要该节点没有明确上报 ERROR (即处于 CONNECTED, CONNECTING 或 初始 DISCONNECTED)，就派发给它！
                if status != ConnectionStatus.ERROR:
                    new_allocations[p_name].add(symbol)
                    assigned = True
                    break
            
            if not assigned:
                logger.error(f"❌ [路由黑洞] 标的 {symbol} 的所有备选数据源 (如 {priority_list}) 均已阵亡，进入盲飞区！")

        # 2. 对比差异，执行兵力调拨
        for p_name, provider in self.streaming_providers.items():
            old_symbols = self.provider_allocations.get(p_name, set())
            new_symbols = new_allocations[p_name]
            
            # 如果该节点的任务发生了变化，重新下发最新的完整任务书
            if old_symbols != new_symbols:
                added = len(new_symbols - old_symbols)
                removed = len(old_symbols - new_symbols)
                logger.info(f"🔄 [运力调拨] {p_name:22s} | 最新承载量: {len(new_symbols):3d} (新增: {added}, 移除: {removed})")
                
                # 如果分配了任务，通知底层驱动刷新 (即便 new_symbols 为空，也通知底层清空)
                asyncio.create_task(provider.subscribe(list(new_symbols)))
                
        # 更新记录底册
        self.provider_allocations = new_allocations

    # ==========================================
    # 🗄️ 历史数据路由 (优先首选源)
    # ==========================================
    async def on_history_request(self, event: HistoryDataRequestEvent):
        if not self.historical_providers: return
        
        # 简单取编队里的第一个历史数据源 (YFinanceMarketProvider)
        provider_name, provider = list(self.historical_providers.items())[0]

        try:
            historical_data = await provider.fetch_history(event.symbol, event.timeframe, event.limit)
            if historical_data:
                history_event = MarketHistoryEvent(
                    timestamp=self.context.now_ts,
                    source_plugin="MarketDataGateway",
                    symbol=event.symbol, timeframe=event.timeframe, data=historical_data
                )
                self.event_bus.publish(history_event)
        except Exception as e:
            logger.error(f"❌ 历史数据获取失败 ({event.symbol}): {e}")