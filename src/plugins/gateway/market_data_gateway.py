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
    量化帝国中枢神经：统一市场数据路由网关 (v6.4 防抖断路器版)
    特性：
    1. 引入双梯队路由机制，彻底根除因节点重连 (CONNECTING) 导致的状态抖动和虚假流量抢占。
    2. 支持插件显式声明 plugin_id 别名，防命名冲突。
    3. 降级数据自愈：备机接管时自动触发历史回填，防止下游 FeatureEngine 数据饥饿。
    1. K线行情流 (Tick/Price): 主备容灾互斥路由 (例如 Futu 崩了切 YFinance)。
    2. 🌟 突发情报流 (News/NLP): 全域广播路由 (发现新闻泵即派发任务)。
    3. 🌟 历史预热物理锁：严格管控底层券商的数据流，只有预热完毕的标的才允许接入实盘 Tick！
    4. 🌟 宏观与微观的物理分流阀：确保指数/ETF只走兜底专线，绝不污染实盘通道！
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
        
        # 🌟 核心新增：记录全系统希望监听的宏观基准 (指数/宏观ETF/连续期货)
        self.macro_symbols: Set[str] = set()
        
        # 记录各节点实时健康状态
        self.provider_statuses: Dict[str, ConnectionStatus] = {}
        
        # 记录各节点当前被分配了哪些标的 (用于差异化下发指令)
        self.provider_allocations: Dict[str, Set[str]] = {}

        # 分市场兵力编排 (按顺位降级)
        self.routing_rules = {
            "US": ["FinnhubMarketProvider", "YFinanceMarketProvider"],
            "HK": ["FutuMarketProvider", "YFinanceMarketProvider"],
            # "CRYPTO": ["BinanceMarketProvider"] # 预留
        }
        self.initial_scan_done = False
        # 🌟 核心新增：预热状态追踪表 {symbol: is_warmed_up}
        self._history_warmed_up: Dict[str, bool] = {}

    async def startup(self):
        logger.info("🌌 行情路由网关 (MarketDataGateway v6.0) 接管请求流，启动智能路由矩阵...")
        
        if not getattr(self.context, "plugins", None):
            logger.error("❌ 致命缺陷：self.context.plugins 为空！")
            return
        
        for name, plugin in self.context.plugins.items():
            if plugin is self: continue
            
            # 🌟 核心升级：企业级命名防冲突机制 (Alias Support)
            # 优先读取插件自己定义的 plugin_id，如果没有，再用类名兜底。
            short_name = getattr(plugin, "plugin_id", plugin.__class__.__name__)
                
            if isinstance(plugin, IHistoricalProvider):
                if short_name in self.historical_providers:
                    logger.warning(f"⚠️ 命名冲突警告：历史节点 [{short_name}] 已存在，将被覆盖！建议配置唯一的 plugin_id。")
                self.historical_providers[short_name] = plugin
                logger.info(f"🔌 [网关编队] 挂载历史源节点: {short_name}")
                
            if isinstance(plugin, IStreamingProvider):
                if short_name in self.streaming_providers:
                    logger.warning(f"⚠️ 命名冲突警告：流式节点 [{short_name}] 已存在，将被覆盖！建议配置唯一的 plugin_id。")
                self.streaming_providers[short_name] = plugin
                self.provider_allocations[short_name] = set()
                # 初始假设它是可用的，直到它主动抛出 ERROR
                self.provider_statuses[short_name] = ConnectionStatus.DISCONNECTED 
                logger.info(f"🔌 [网关编队] 挂载流式源节点: {short_name}")
                
            if isinstance(plugin, INewsProvider):
                if short_name in self.news_providers:
                    logger.warning(f"⚠️ 命名冲突警告：舆情节点 [{short_name}] 已存在，将被覆盖！建议配置唯一的 plugin_id。")
                self.news_providers[short_name] = plugin
                logger.info(f"🔌 [网关编队] 挂载舆情源节点: {short_name}")
                
        # ==========================================
        # 🌟 V6.6 核心强化：幽灵舰队健康自检雷达
        # ==========================================
        missing_providers = set()
        for market, p_list in self.routing_rules.items():
            for p_name in p_list:
                if p_name not in self.streaming_providers:
                    missing_providers.add(p_name)
        
        if missing_providers:
            logger.error("=" * 60)
            logger.error(f"🚨 严重路由配置遗漏：网关矩阵期望调度备用节点，但系统未加载它们！")
            logger.error(f"   缺失节点 (幽灵舰队): {list(missing_providers)}")
            logger.error(f"👉 修复方案：请务必检查 config.yaml 文件的 `plugins:` 列表，将其补齐！")
            logger.error("=" * 60)
            
        
        # 尝试进行第一波初始化扫描
        self._scan_providers()
        self.initial_scan_done = True
        
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        self.event_bus.subscribe(HistoryDataRequestEvent, self.on_history_request)
        self.event_bus.subscribe(ProviderStatusEvent, self.on_provider_status)
        # 🌟 核心新增：订阅历史捷报，用于解锁实盘阀门
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history_received)

    async def shutdown(self):
        self.event_bus.unsubscribe(SubscribeRequestEvent, self.on_subscribe_request)
        self.event_bus.unsubscribe(HistoryDataRequestEvent, self.on_history_request)
        self.event_bus.unsubscribe(ProviderStatusEvent, self.on_provider_status)
        self.event_bus.unsubscribe(MarketHistoryEvent, self.on_market_history_received)
        logger.info("🌌 行情路由网关已休眠。")
        
    # ==========================================
    # 🔍 动态寻址核心：免疫配置文件顺序
    # ==========================================
    def _scan_providers(self) -> bool:
        """扫描并动态挂载新增的 Provider。返回是否有新节点加入。"""
        if not getattr(self.context, "plugins", None): return False
        
        new_mounted = False
        for full_name, plugin in self.context.plugins.items():
            if plugin is self: continue
                
            short_name = getattr(plugin, "plugin_id", plugin.__class__.__name__)
            
            # 动态挂载历史节点
            if hasattr(plugin, "fetch_history") and short_name not in self.historical_providers:
                self.historical_providers[short_name] = plugin
                logger.info(f"🔌 [网关编队] 捕获并挂载历史源节点: {short_name}")
                new_mounted = True
                
            # 动态挂载流式节点
            if hasattr(plugin, "subscribe") and short_name not in self.streaming_providers:
                self.streaming_providers[short_name] = plugin
                self.provider_allocations[short_name] = set()
                self.provider_statuses[short_name] = ConnectionStatus.CONNECTED 
                logger.info(f"🔌 [网关编队] 捕获并挂载流式源节点: {short_name}")
                new_mounted = True
                
            # 动态挂载资讯节点
            if hasattr(plugin, "subscribe_news") and short_name not in self.news_providers:
                self.news_providers[short_name] = plugin
                logger.info(f"🔌 [网关编队] 捕获并挂载舆情源节点: {short_name}")
                new_mounted = True

        # 如果这是第一次扫描且有缺失，打印柔性警告
        if not self.initial_scan_done and new_mounted:
            missing_providers = set()
            for market, p_list in self.routing_rules.items():
                for p_name in p_list:
                    if p_name not in self.streaming_providers:
                        missing_providers.add(f"[{market}] {p_name}")
            
            if missing_providers:
                logger.warning("=" * 60)
                logger.warning(f"🚨 路由矩阵自检提示：以下预设的备选节点目前未被加载:")
                logger.warning(f"   缺失节点: {list(missing_providers)}")
                logger.warning(f"👉 如果它们在配置文件中位于网关之后，稍后将被自动捕获。")
                logger.warning("=" * 60)
                
        return new_mounted

    # ==========================================
    # 🚦 核心控制流：流量接管与再平衡
    # ==========================================
    async def on_subscribe_request(self, event: SubscribeRequestEvent):
        # 🌟 惰性防御：收到请求时，如果发现兵力不足，再次扫描收编后加载的部队！
        if self._scan_providers():
            logger.info("✨ [动态扩军] 探测到新编入列的数据源节点，矩阵已更新。")
            
        """外部系统申请监控新标的"""
        logger.info(f"🚦 [网关路由] 接收实盘监控请求: {event.symbols}")
        
        trading_symbols = []
        macro_symbols = []
        
        # 🛡️ 核心改造：物理分流阀 (Routing Splitter)
        for sym in event.symbols:
            # 🌟 识别宏观基准：包含 ^ (指数), = (期货), 或指定的宏观平替 ETF (SPY, UUP, QQQ)
            if "^" in sym or "=" in sym or sym.endswith("SPY") or sym.endswith("UUP") or sym.endswith("QQQ"):
                macro_symbols.append(sym)
            else:
                trading_symbols.append(sym)

        # 🌟 历史预热状态：所有标的（无论宏观还是微观）都需要历史 K 线，统一初始化
        for sym in event.symbols:
            if sym not in self._history_warmed_up:
                self._history_warmed_up[sym] = False

        if macro_symbols:
            logger.info(f"🛡️ [网关分流] 拦截到宏观基准标的 {macro_symbols}，直接导入特权专线。")
            self.macro_symbols.update(macro_symbols)
            
        if trading_symbols:
            # 仅将纯正的交易标的并入活跃池，供底层负载均衡
            self.active_symbols.update(trading_symbols)
        
        # 触发一次全盘流量再平衡
        await self._rebalance_routing()

        # 📰 资讯源采取全量广播，且坚决物理切断对宏观指数的订阅！
        if trading_symbols:
            for provider_name, provider in self.news_providers.items():
                logger.debug(f"📰 [新闻分发] 向 {provider_name} 投递纯交易标的: {trading_symbols}")
                asyncio.create_task(provider.subscribe_news(list(trading_symbols)))

    async def on_provider_status(self, event: ProviderStatusEvent):
        """底层引擎心跳监控，触发动态容灾/抢占"""
        name = event.provider_name
        new_status = event.status
        
         # 🌟 惰性防御：收到陌生部队的心跳？马上尝试扫描收编它！
        if name not in self.streaming_providers: 
            if self._scan_providers() and name in self.streaming_providers:
                logger.info(f"✨ [动态扩军] 收到陌生心跳，已成功将 {name} 编入网关矩阵。")
            else:
                return
        
        if name not in self.streaming_providers: return
       
        old_status = self.provider_statuses.get(name)
        self.provider_statuses[name] = new_status
       
        # 状态发生关键实质性变化时，触发流量再平衡
        if old_status != new_status:
            if new_status == ConnectionStatus.ERROR:
                logger.warning(f"🚨 [防线击穿] 节点 {name} 报告异常宕机！网关正在执行流量剥离与降级转置...")
            elif new_status == ConnectionStatus.CONNECTED and old_status in [ConnectionStatus.ERROR, ConnectionStatus.DISCONNECTED]:
                logger.info(f"🛡️ [防线恢复] 节点 {name} 重新上线，参与高优流量抢占计算...")
            
            await self._rebalance_routing()
            
    # ==========================================
    # 🌟 核心拦截机制：历史捷报解锁实盘阀门
    # ==========================================
    async def on_market_history_received(self, event: MarketHistoryEvent):
        """接收到历史预热完毕的信号，通知底层流引擎放行该标的的 Tick"""
        symbol = event.symbol
        if not self._history_warmed_up.get(symbol, False):
            self._history_warmed_up[symbol] = True
            logger.info(f"🟢 [网关开闸] {symbol} 历史数据已就绪，正式接通底层实盘数据流！")
            
            # 寻找负责该标的的底层节点，正式下发流式订阅指令
            for p_name, allocated_symbols in self.provider_allocations.items():
                if symbol in allocated_symbols:
                    provider = self.streaming_providers.get(p_name)
                    if provider:
                        # 只下发该节点下已经完成预热的标的
                        ready_symbols = {s for s in allocated_symbols if self._history_warmed_up.get(s, False)}
                        asyncio.create_task(provider.subscribe(list(ready_symbols)))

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
            
            # 🥇 第一梯队：优先分配给处于绝对 CONNECTED (连通) 的健康节点
            for p_name in priority_list:
                if p_name not in self.streaming_providers:
                    continue
                    
                status = self.provider_statuses.get(p_name, ConnectionStatus.DISCONNECTED)
                if status == ConnectionStatus.CONNECTED:
                    new_allocations[p_name].add(symbol)
                    assigned = True
                    break
            
            # 🥈 第二梯队：若第一梯队全军覆没，退而求其次寻找未明确报错的节点 (如 CONNECTING 试探期)
            if not assigned:
                for p_name in priority_list:
                    if p_name not in self.streaming_providers:
                        continue
                        
                    status = self.provider_statuses.get(p_name, ConnectionStatus.DISCONNECTED)
                    if status != ConnectionStatus.ERROR:
                        new_allocations[p_name].add(symbol)
                        assigned = True
                        break
            
            if not assigned:
                logger.error(f"❌ [路由黑洞] 标的 {symbol} 的所有备选数据源 (如 {priority_list}) 均已阵亡，进入盲飞区！")
                
        # 🌟 核心防线强插：将【宏观基准】特权绑定给 YFinance，绝不允许分配给 Finnhub/Futu
        if self.macro_symbols:
            yf_name = "YFinanceMarketProvider"
            if yf_name in new_allocations:
                new_allocations[yf_name].update(self.macro_symbols)
            else:
                logger.error(f"❌ [路由黑洞] YFinanceMarketProvider 未挂载！宏观基准 {self.macro_symbols} 无法获取实盘行情！")


        # 2. 对比差异，执行兵力调拨
        for p_name, provider in self.streaming_providers.items():
            old_symbols = self.provider_allocations.get(p_name, set())
            new_symbols = new_allocations[p_name]
            
            # 如果该节点的任务发生了变化，重新下发最新的完整任务书
            if old_symbols != new_symbols:
                added_symbols = new_symbols - old_symbols
                removed_symbols = old_symbols - new_symbols
                # 🌟 核心拦截逻辑：扣留未预热标的，只放行已预热标的
                ready_symbols = {s for s in new_symbols if self._history_warmed_up.get(s, False)}
                waiting_symbols = new_symbols - ready_symbols
                
                if waiting_symbols:
                    logger.info(f"⏳ [网关锁流] 暂扣 {p_name} 针对 {waiting_symbols} 的实盘通道，等待历史装填完毕...")
                    
                added = len(added_symbols)
                removed = len(removed_symbols)
                logger.info(f"🔄 [运力调拨] {p_name:22s} | 最新承载量: {len(new_symbols):3d} (新增: {added}, 移除: {removed})")
                
                # 如果分配了任务，通知底层驱动刷新 (即便 new_symbols 为空，也通知底层清空)
                asyncio.create_task(provider.subscribe(list(new_symbols)))
                
                # 🌟 【降级数据自愈策略】(针对 FeatureEngine 数据不足)
                # 当备用节点接管（或初次冷启动分配）时，行情流可能已经出现了断层。
                # 此时网关主动向总线发射历史数据拉取请求，触发历史源(如 YFinance)去拉最新 K 线，
                # 让策略层的 FeatureEngine (bulk_load) 瞬间填补数据空洞，彻底解决“不足20根”的报错！
                for sym in added_symbols:
                    self.event_bus.publish(HistoryDataRequestEvent(
                        timestamp=self.context.now_ts,
                        source_plugin="MarketDataGateway_Failover",
                        symbol=sym,
                        timeframe="5M",  # 补齐 5分钟 级别
                        limit=100        # 拉取充足的历史以预热 MA/MACD 
                    ))
                
                # 如果底层实现了 unsubscribe，则触发退订逻辑释放资源
                if removed > 0 and hasattr(provider, "unsubscribe"):
                    asyncio.create_task(provider.unsubscribe(list(removed_symbols)))
                
        # 更新记录底册
        self.provider_allocations = new_allocations
        
        # ==========================================
        # 📰 轨道二：非结构化情报源路由 (全域广播机制)
        # ==========================================
        # 资讯不需要主备互斥，而是全面广播，让各路雷达共同工作
        for name, plugin in self.context.plugins.items():
            # 🦆 鸭子类型嗅探：只要组件拥有 subscribe_news 方法，就认为是新闻泵
            if hasattr(plugin, "subscribe_news"):
                try:
                    # 并发下发指令，不需要 await 阻塞主路由流程
                    asyncio.create_task(plugin.subscribe_news(list(self.active_symbols)))
                except Exception as e:
                    logger.error(f"❌ [情报下发] 分配任务至 {name} 失败: {e}")

    # ==========================================
    # 🗄️ 历史数据路由 (优先首选源)
    # ==========================================
    async def on_history_request(self, event: HistoryDataRequestEvent):
        # 🌟 惰性防御：拉取历史数据前也扫描一次
        if not self.historical_providers: 
            self._scan_providers()
            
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