from collections import deque
import inspect
import logging
import json
import os
import asyncio
from pathlib import Path
from datetime import datetime
import aiohttp
import yfinance as yf
from typing import List, Dict, Any, Optional, Set

import pandas as pd
from src.plugins.portfolio.allocator import KellyAllocator
from src.plugins.risk.compliance_engine import ComplianceRuleEngine
from src.core.utils import format_to_yf_symbol
from src.plugins.tools.narrative_tools import SectorHeatmapTool, WebSearchTool
from src.core.llm.llm_client import LLMClientRouter
from src.core.agentic_tools import ToolRegistry
from src.core.component import BaseComponent
from src.core.models import AIDecisionEvent, AccountSyncEvent, FillEvent, StockEntity, TickEvent, SignalEvent, ActionType
from src.plugins.strategies.feature_engine import FeatureEngine
from src.plugins.domain_ports import IPortfolioService
from src.plugins.domain_events import (
    AgentWakeUpEvent, CorporateActionEvent, HistoryDataRequestEvent, MacroRegimeChangeEvent, MarketHistoryEvent, PenaltyBoxEvent, PortfolioRiskEvent, SubscribeRequestEvent, 
    NewsEvent, TaskScheduleRequestEvent, AITokenUsageEvent
)

# 🌟 引入刚刚拆分出的 4 大职能部门
from src.plugins.strategies.components.memory_context_manager import MemoryContextManager
from src.plugins.strategies.components.dynamic_threshold_calculator import DynamicThresholdCalculator
from src.plugins.strategies.components.cio_judge_engine import CIOJudgeEngine
from src.plugins.strategies.components.swarm_coordinator import SwarmCoordinator

# 引入探员与工具
from src.plugins.tools.alternative_tools import DarkPoolBlockTradeTool, SupplyChainRippleTool, UnusualOptionsScannerTool
from src.plugins.strategies.agents.macro_agents import BlackSwanProphetAgent, CrossAssetArbiterAgent
from src.plugins.strategies.agents.sentient_agents import NarrativeSurferAgent, SentimentHoundAgent
from src.plugins.tools.macro_tools import EconomicCalendarTool, MacroResonanceTool
from src.plugins.tools.research_tools import EarningsConsensusTool, InsiderTradingTool, LocalResearchTool
from src.plugins.tools.smart_money_tools import OptionsOddsTool
from src.plugins.tools.alpha_tools import OrderBookImbalanceTool, ShortSqueezeScannerTool
from src.plugins.strategies.agents.fundamental_agents import EarningsHackerAgent, SmartMoneyTrackerAgent
from src.plugins.risk.rules import MarketTimeRule, PreFlightContext
from src.plugins.strategies.agents.technical_agents import BreakoutSniperAgent, MeanReversionAgent, TrendFollowerAgent
from src.plugins.strategies.strategy_executor import StrategyExecutor
from src.plugins.strategies.components.dynamic_weight_controller import DynamicWeightController

logger = logging.getLogger("AIAgentStrategy")

class AIAgentStrategy(BaseComponent):
    """
    赛博华尔街战略指挥部 (v7.0 - 架构脱胎换骨版)
    移除所有硬编码规则与冷却状态字典，纯粹作为 Alpha 挖掘引擎与流水线车间。
    """
    plugin_id = "AIAgentStrategy"
    
    def on_init(self) -> None:
        """
        同步装配期：仅做静态配置读取与组件声明。
        严禁在此处调用任何 await 或数据库 I/O 逻辑。
        """
        # ==========================================
        # 1. 读取 Config 静态配置 (仅暂存，不查库)
        # ==========================================
        self.base_watch_list = self.context.config.get("system", {}).get("watch_list", [])
        self.watch_list: List[str] = []  # 延后至 startup 阶段填充
        
        strategy_config = self.context.config.get("plugin_configs", {}).get("AIAgentStrategy", {})
        
        self.language = strategy_config.get("language", "zh")
        self.llm_router = LLMClientRouter(self.context)
        self.preferred_provider = strategy_config.get("llm_provider", "deepseek")
        
        self.max_position_limit = strategy_config.get("max_position_limit", 100)
        self.compliance_engine = ComplianceRuleEngine(strategy_config)
        
        self.session: Optional[aiohttp.ClientSession] = None
        self.feature_engine = FeatureEngine(max_window=20)
        
        # 🌟 这些字典必须先声明为空，等 watch_list 确定后再初始化
        self.latest_features: Dict[str, dict] = {}
        self.is_thinking: Dict[str, bool] = {}
        self.news_sentiment_memory: Dict[str, deque] = {}
        self.news_buffer: Dict[str, deque] = {}
        self.last_news_time: Dict[str, float] = {}
        self.last_feature_calc_time: Dict[str, float] = {}
        self._history_ready: Dict[str, bool] = {}
        
        self.feature_calc_interval = strategy_config.get("feature_calc_interval", 10.0)
        self.macro_regime = "MACRO_TRANSITION" 
        self._macro_ready = False 
        self.is_running = False
        
        # 组装工具与探员
        self.tool_registry = ToolRegistry()
        self._register_tools()
        self.agents = self._init_agents()
        
        # ==========================================
        # 2. 动态获取物理数据库路径 (兼容相对路径执行)
        # ==========================================
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        db_path = os.path.join(project_root, "data", "quant_system.db")
        if not os.path.exists(db_path):
            db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
        
        # 🌟 实例化职能部门微组件
        self.memory_manager = MemoryContextManager(self.context, self.language)
        self.cio_engine = CIOJudgeEngine(self.language)
        self.threshold_calculator = DynamicThresholdCalculator()
        
        # 3. 🌟 挂载 RL 核心：实例化动态权重控制器
        self.weight_controller = DynamicWeightController(db_path=db_path, alpha=0.15)
        
        # 4. 🌟 权力交接：将权重控制器注射给 Swarm 调度器
        self.swarm_coordinator = SwarmCoordinator(self.agents, self.tool_registry, self.weight_controller)
        
        # 🌟 Phase 3: 实例化全局凯利资金调度器
        self.portfolio_allocator = KellyAllocator(default_win_loss_ratio=1.5, max_position_weight=0.25)

    async def _build_dynamic_decision_pool(self):
        """
        🌟 异步装载期：安全访问数据库，构建攻防一体的动态决策池
        """
        watch_set: Set[str] = set()
        
        # 1. 灌入静态配置
        for ticker in self.base_watch_list:
            norm_ticker = self._normalize_ticker(ticker)
            if norm_ticker: watch_set.add(norm_ticker)
            
        data_recorder = self.context.get_component("DataRecorder")
        if not data_recorder:
            logger.error("🚨 致命异常: 未能在上下文中找到 DataRecorder，系统将仅监控静态标的！")
        else:
            # 2. 灌入真实持仓 (防守池)
            try:
                # 兼容返回 Dict 或 Str 的情况
                holdings = await data_recorder.get_positions() if inspect.iscoroutinefunction(data_recorder.get_positions) else data_recorder.get_positions()
                for pos in holdings:
                    sym = pos.get('symbol') if isinstance(pos, dict) else pos
                    if sym:
                        norm_ticker = self._normalize_ticker(sym)
                        if norm_ticker: watch_set.add(norm_ticker)
                logger.info(f"🏦 [构建标的池] 已融合当前真实持仓。")
            except Exception as e:
                logger.error(f"🚨 读取持仓股票失败: {e}", exc_info=True)

            # 3. 灌入量化海选池 (进攻池)
            try:
                # 兼容返回 Dict 或 Str 的情况
                filtered_targets = await data_recorder.get_today_screened_targets(top_n=3) if inspect.iscoroutinefunction(data_recorder.get_today_screened_targets) else data_recorder.get_today_screened_targets(top_n=3)
                for target in filtered_targets:
                    sym = target.get('symbol') if isinstance(target, dict) else target
                    if sym:
                        norm_ticker = self._normalize_ticker(sym)
                        if norm_ticker: watch_set.add(norm_ticker)
                logger.info(f"🎯 [构建标的池] 已融合今日量化筛选目标。")
            except Exception as e:
                logger.error(f"🚨 读取过滤股票失败: {e}", exc_info=True)

        self.watch_list = sorted(list(watch_set))
        logger.info(f"✅ 动态决策池装载完成！最终接管标的: {self.watch_list}")

        # 4. 根据最新的 watch_list 初始化所有内存状态字典
        self.latest_features = {sym: {} for sym in self.watch_list}
        self.is_thinking = {sym: False for sym in self.watch_list}
        self.news_sentiment_memory = {sym: deque(maxlen=50) for sym in self.watch_list}
        self.news_buffer = {sym: deque(maxlen=20) for sym in self.watch_list}
        self.last_news_time = {sym: 0.0 for sym in self.watch_list}
        self.last_feature_calc_time = {sym: 0.0 for sym in self.watch_list}
        self._history_ready = {sym: False for sym in self.watch_list}

    def _register_tools(self):
        tools = [
            LocalResearchTool, EarningsConsensusTool, OptionsOddsTool, InsiderTradingTool, MacroResonanceTool, 
            WebSearchTool, SectorHeatmapTool, ShortSqueezeScannerTool, EconomicCalendarTool, OrderBookImbalanceTool,
            UnusualOptionsScannerTool, DarkPoolBlockTradeTool
        ]
        for T in tools: self.tool_registry.register(T(language=self.language))
        self.tool_registry.register(SupplyChainRippleTool())

    def _init_agents(self):
        return [
            TrendFollowerAgent(self.language), MeanReversionAgent(self.language), BreakoutSniperAgent(self.language),
            BlackSwanProphetAgent(self.language), SentimentHoundAgent(self.language), EarningsHackerAgent(self.language),
            CrossAssetArbiterAgent(self.language), SmartMoneyTrackerAgent(self.language), NarrativeSurferAgent(self.language)
        ]

    def _get_portfolio(self) -> Optional[Any]:
        if self.context.portfolio is not None:
            return self.context.portfolio
        if hasattr(self.context, 'plugins'):
            for plugin in self.context.plugins.values():
                if isinstance(plugin, IPortfolioService):
                    self.context.portfolio = plugin
                    return plugin
        return None

    @property
    def positions(self) -> Dict[str, int]:
        port = self._get_portfolio()
        return port.global_positions if port else {}

    async def startup(self) -> None:
        self.is_running = True
        self.session = aiohttp.ClientSession()
       
        # 🌟 核心防弹衣：在正式订阅网络流前，必须先完成动态决策池的构建！
        await self._build_dynamic_decision_pool()
         
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history)
        self.event_bus.subscribe(NewsEvent, self.on_news_received)
        self.event_bus.subscribe(MacroRegimeChangeEvent, self.on_macro_change) 
        self.event_bus.subscribe(AgentWakeUpEvent, self.on_agent_wakeup) 
        self.event_bus.subscribe(CorporateActionEvent, self.on_corporate_action)
        self.event_bus.subscribe(PortfolioRiskEvent, self.on_portfolio_risk) 
        
        # 🌟 订阅风控惩罚箱事件
        self.event_bus.subscribe(PenaltyBoxEvent, self.on_penalty_box)
        # 🌟 监听账户同步事件，为 Phase 5 宏观熔断提供弹药！
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        
        logger.info(f"🤖 AI 战略内阁已就绪 (终极微服务流水线版) | 语言: {self.language}")
        await asyncio.sleep(1.0)
        
        await self.compliance_engine.init_db()
        await self.compliance_engine.load_state()
        
        for sym in self.watch_list:
            self.event_bus.publish(HistoryDataRequestEvent(timestamp=self.context.now_ts, source_plugin="AIAgentStrategy", symbol=sym, timeframe="5M", limit=100))
        self.event_bus.publish(SubscribeRequestEvent(source_plugin="AIAgentStrategy", timestamp=self.context.now_ts, symbols=self.watch_list))
        asyncio.create_task(self._init_calendar_and_scheduler())

    async def shutdown(self) -> None:
        
        self.event_bus.unsubscribe(TickEvent, self.on_tick)
        self.event_bus.unsubscribe(MarketHistoryEvent, self.on_market_history)
        self.event_bus.unsubscribe(NewsEvent, self.on_news_received)
        self.event_bus.unsubscribe(MacroRegimeChangeEvent, self.on_macro_change) 
        self.event_bus.unsubscribe(AgentWakeUpEvent, self.on_agent_wakeup) 
        self.event_bus.unsubscribe(CorporateActionEvent, self.on_corporate_action)
        self.event_bus.unsubscribe(PortfolioRiskEvent, self.on_portfolio_risk) 
        self.event_bus.unsubscribe(PenaltyBoxEvent, self.on_penalty_box)# 👇 取消订阅
        self.event_bus.unsubscribe(AccountSyncEvent, self.on_account_sync)
        self.is_running = False
        if self.session and not self.session.closed:
            await self.session.close()
        logger.info("🤖 AI 战略内阁下线。")
        
    # 🌟 新增：收到账户资金更新后，立刻提交给合规引擎巡查宏观熔断阈值
    async def on_account_sync(self, event: AccountSyncEvent):
        total_assets = float(event.account_data.get("total_assets", 0.0))
        if total_assets > 0:
            self.compliance_engine.update_global_assets(total_assets, self.context.now_ts)
        
    async def on_penalty_box(self, event: PenaltyBoxEvent) -> None:
        """交由合规引擎处理小黑屋逻辑"""
        penalty_end_time = self.context.now_ts + event.duration_seconds
        self.compliance_engine.record_penalty(event.symbol, penalty_end_time)
        logger.error(f"🛑 [合规封印] 接收到风控黄牌！{event.symbol} 被注入惩罚名单。")
        
    async def on_portfolio_risk(self, event: PortfolioRiskEvent) -> None:
        if event.var_ratio > 0.08:
            hedge_symbol = "US.SQQQ" 
            now = self.context.now_ts
            # 简易对冲发单，绕过规则管线直接发射
            sig = SignalEvent(
                timestamp=now, source_plugin="AIAgentStrategy", symbol=hedge_symbol, action=ActionType.BUY, suggested_quantity=100, confidence_score=100.0, 
                rationale=f"Systematic Hedge Triggered. Portfolio VaR reached {event.var_ratio*100:.2f}%. Buying Inverse ETF.", price=0.0, order_type="MARKET", algo_name="NONE"
            )
            self.event_bus.publish(sig)
    
    async def _init_calendar_and_scheduler(self):
        import os, json, time
        cache_file = "data/earnings_cache.json"
        # 1. 尝试读取本地缓存 (有效期 7 天)
        earnings_cache = {}
        if os.path.exists(cache_file) and time.time() - os.path.getmtime(cache_file) < 86400 * 7:
            with open(cache_file, "r") as f:
                earnings_cache = json.load(f)
        
        for sym in self.watch_list:
            # 🌟 强化过滤：屏蔽宏观指数(^)、ETF(SPY/QQQ)、期货(=)及加密货币(-)的财报查询，防止 yfinance 污染控制台
            if "^" in sym or sym.endswith("SPY") or sym.endswith("QQQ") or "=" in sym or "-" in sym or sym.startswith("CRYPTO."): continue
            try:
                yf_sym = format_to_yf_symbol(sym)
                
                # 2. 如果缓存有，直接用，瞬间完成，0 CPU 消耗！
                if yf_sym in earnings_cache:
                    earnings_ts = earnings_cache[yf_sym]
                else:
                    def fetch_date():
                        tk = yf.Ticker(yf_sym)
                        dates = tk.earnings_dates
                        if dates is not None and not dates.empty:
                            now_utc = pd.Timestamp.now(tz='UTC')
                            future = dates[dates.index > now_utc].sort_index()
                            if not future.empty: return future.index[0].timestamp()
                        return None
                    earnings_ts = await asyncio.to_thread(fetch_date)
                    
                    if earnings_ts:
                        earnings_cache[yf_sym] = earnings_ts
                        # 更新缓存文件
                        os.makedirs("data", exist_ok=True)
                        with open(cache_file, "w") as f:
                            json.dump(earnings_cache, f)
                            
                if earnings_ts:
                    earnings_dt = datetime.fromtimestamp(earnings_ts)
                    delay = (earnings_ts - 86400) - self.context.now_ts
                    if delay > 0:
                        self.event_bus.publish(TaskScheduleRequestEvent(
                            timestamp=self.context.now_ts, source_plugin="AIAgentStrategy", agent_name="Earnings_Hacker", symbol=sym, delay_seconds=delay,
                            context_data={"phase": "pre_earnings", "track_day": 0, "target_date": str(earnings_dt.date())}
                        ))
            except Exception:
                logger.warning(f"⚠️ 无法获取 {sym} 的财报日期，可能是因为该标的不存在或 yfinance 数据源问题。")

    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if symbol not in self.watch_list: return
        if event.entity.price <= 0: return
        
        # 🚨 终极防线：如果历史数据（250根）还没装载完毕，任何抢跑的 Tick 统统击毙！
        if not self._history_ready.get(symbol, False):
            return
        
        now = self.context.now_ts
        # 🌟 修复 1：在最前面统一提取 current_price，彻底消灭后文的 NameError
        current_price = event.entity.price

        if symbol in self.latest_features:
            self.latest_features[symbol]["current_price"] = event.entity.price
        else:
            self.latest_features[symbol] = {"current_price": event.entity.price}

        if now - self.last_feature_calc_time.get(symbol, 0) < self.feature_calc_interval:
            return

        self.last_feature_calc_time[symbol] = now
        
        # 🌟 核心物理提速 1：将繁重的增量特征计算交由后台线程处理，让出主循环！
        features = await asyncio.to_thread(self.feature_engine.push_and_extract, event.entity)
        if not features: return
            
        features["current_price"] = event.entity.price
        self.latest_features[symbol] = features
        if self.is_thinking.get(symbol, False) or not getattr(self, '_macro_ready', False): return
        
        has_news = False
        if self.news_buffer.get(symbol):
            features["Latest_News"] = "\n".join(list(self.news_buffer[symbol])[-5:])
            self.news_buffer[symbol].clear()
            has_news = True
            
        # 🌟 物理提纯：获取当前真实持仓，用于喂给宏观镇压防线
        port = self._get_portfolio()
        current_positions = port.global_positions if port else {}
            
        # 🌟 核心修复：完美注入 positions 和 macro_regime 状态给底层安全检查
        ctx = PreFlightContext(
            symbol=symbol, 
            current_time=now, 
            current_price=current_price, 
            features=features, 
            has_news=has_news,
            positions=current_positions
        )
        ctx.macro_regime = self.macro_regime # 动态注入大盘状态

        passed, reason = await self.compliance_engine.evaluate_pre_inference(ctx)
        
        if not passed: 
            # 💡 新增：加入 debug 级别日志。
            # 如果您想看到到底是哪个规则在拦截，可以将系统的日志级别调为 DEBUG。
            # 平时 INFO 级别下，这里依然是纯净无声的。
            logger.debug(f"🤫 [静默拦截] {symbol} 唤醒终止: {reason}")
            return
            
        # 通过第一道海关！记录状态，并唤醒大脑
        self.compliance_engine.record_meeting(symbol, now, current_price)
        self.is_thinking[symbol] = True
        asyncio.create_task(self._think_and_act(symbol, features.copy(), has_news=has_news))

    async def on_news_received(self, event: NewsEvent) -> None:
        symbol = event.symbol
        if symbol not in self.watch_list: return
        
        # 🌟 方案二：物理剔除过期新闻 (大于 6 小时 / 21600 秒)
        delay_seconds = self.context.now_ts - event.published_ts
        if delay_seconds > 21600:
            logger.debug(f"🗑️ [新闻保鲜拦截] {symbol} 新闻延迟 {int(delay_seconds)} 秒，已超 6 小时保质期，被物理抛弃。")
            return
        
        features = self.latest_features.get(symbol, {})
        
        time_str = datetime.fromtimestamp(event.published_ts).strftime('%H:%M')
        # 🌟 优化：优先使用汉化后的标题和摘要喂给大模型
        display_title = getattr(event, 'translated_title', event.title)
        display_content = getattr(event, 'translated_content', event.content)
        self.news_buffer[symbol].append(f"[{time_str}] {display_title} - {display_content}")
        self.news_sentiment_memory[symbol].append({"ts": event.published_ts, "score": getattr(event, 'sentiment_score', 0.0), "title": event.title})
        
        now = self.context.now_ts
        if not getattr(self, '_macro_ready', False) or self.is_thinking.get(symbol, False) or (now - self.last_news_time.get(symbol, 0) < 60.0): return
        
        # 🌟 同步注入风控参数
        port = self._get_portfolio()
        current_positions = port.global_positions if port else {}
        
        ctx = PreFlightContext(
            symbol=symbol, 
            current_time=now,
            positions=current_positions
        )
        ctx.macro_regime = self.macro_regime # 动态注入

        rule = MarketTimeRule()
        rule.evaluate(ctx)
        if ctx.is_rejected: return
                
        features_copy = features.copy()
        features_copy["Latest_News"] = "\n".join(list(self.news_buffer[symbol])[-5:])
        self.news_buffer[symbol].clear()
        self.last_news_time[symbol] = now
        self.compliance_engine.record_meeting(symbol, now, features.get("current_price", 0.0))
        self.is_thinking[symbol] = True
        
        asyncio.create_task(self._think_and_act(symbol, features_copy, has_news=True))

    async def on_market_history(self, event: MarketHistoryEvent):
        if event.symbol not in self.watch_list: return
        
        # 🌟 核心物理提速 2：将启动时大批量 K 线的装载与特征预热交由后台线程！
        await asyncio.to_thread(self.feature_engine.bulk_load, event.symbol, event.data)
        
        # 🌟 核心防弹衣：装填完毕后，正式颁发“实盘许可证”！
        self._history_ready[event.symbol] = True
        
        if event.data:
            mock_tick = StockEntity(timestamp=event.data[-1].get("timestamp", 0), symbol=event.symbol, price=event.data[-1].get("close_price", 0.0), volume=event.data[-1].get("volume", 0))
            
            # 这里也是 Pandas 运算，同样踢进线程池
            features = await asyncio.to_thread(self.feature_engine.push_and_extract, mock_tick)
            
            if features:
                features["current_price"] = mock_tick.price
                self.latest_features[event.symbol] = features

    async def on_macro_change(self, event: MacroRegimeChangeEvent) -> None:
        self.macro_regime = event.new_regime
        if not getattr(self, '_macro_ready', False):
            self._macro_ready = True

    async def on_corporate_action(self, event: CorporateActionEvent) -> None:
        # 🌟 核心物理提速 3：将除权除息导致的全局 K 线数据清洗踢入后台线程！
        await asyncio.to_thread(self.feature_engine.apply_corporate_action, event)
        if event.symbol in self.latest_features: self.latest_features[event.symbol].clear()
           
    async def on_agent_wakeup(self, event: AgentWakeUpEvent):
        symbol = event.symbol
        target_agent = next((a for a in self.agents if a.name == event.agent_name), None)
        if not target_agent: return
        features = self.latest_features.get(symbol, {}).copy()
        features["WakeUp_Memory_Context"] = event.context_data 
        
        self.is_thinking[symbol] = True
        try:
            client = self.llm_router.get_preferred_provider(self.preferred_provider)
            if not client or not self.session: return
            res = await StrategyExecutor.run_agent(
                agent=target_agent, symbol=symbol, features=features, llm_client=client, session=self.session, tool_registry=self.tool_registry,
                token_tracker=lambda p, c, m: self._record_token_usage(target_agent.name, m, p, c)
            )
            if len(res) == 3 and res[2] and res[2].get("action") == "SCHEDULE_WAKEUP":
                self.event_bus.publish(TaskScheduleRequestEvent(timestamp=self.context.now_ts, source_plugin="AIAgentStrategy", agent_name=target_agent.name, symbol=symbol, delay_seconds=res[2]["delay_seconds"], context_data=res[2]["context_data"]))
        except Exception: pass
        finally: self.is_thinking[symbol] = False 

    # ==========================================
    # 🌟 核心组装流水线 (The Pipeline)
    # ==========================================
    async def _think_and_act(self, symbol: str, features: Dict[str, Any], has_news=True):
        try:
            # 1. 环境注入
            features["current_ts"] = self.context.now_ts
            features["buying_power"] = getattr(self._get_portfolio(), "global_buying_power", 0.0)
            features["Macro_Regime"] = self.macro_regime
            if self.context.portfolio:
                features["Position_Qty"] = self.context.portfolio.get_global_symbol_qty(symbol)
            else:
                features["Position_Qty"] = 0 
            
            # 2. NLP 情感物理衰减 (转交 Memory 管家)
            dec_sentiment, valid_mem = self.memory_manager.calculate_decayed_sentiment(symbol, features["current_ts"], {sym: list(dq) for sym, dq in self.news_sentiment_memory.items()})
            self.news_sentiment_memory[symbol] = deque(valid_mem, maxlen=50)
            features["NLP_Decayed_Sentiment"] = dec_sentiment
            
            # 3. 提取 RAG 记忆 (转交 Memory 管家)
            memory_report = await self.memory_manager.get_rag_memory(symbol)
            
            client = self.llm_router.get_preferred_provider(self.preferred_provider)
            if not client: return
            
            # 4. 并发收集探员选票 (转交 Swarm 调度器)
            def tk_tracker(agent_name, m, p, c): self._record_token_usage(agent_name, m, p, c)
            rep_sum, agent_votes, veto_dec, intents = await self.swarm_coordinator.conduct_meeting(symbol, features, client, self.session, tk_tracker)
            
            # 发布探员的挂起意图
            for intent in intents:
                self.event_bus.publish(TaskScheduleRequestEvent(timestamp=self.context.now_ts, source_plugin="AIAgentStrategy", **intent))
                
            features["agent_votes"] = agent_votes
            
            # 5. 执行 CIO 裁决
            if veto_dec:
                decision = veto_dec
            else:
                if not rep_sum: decision = {"action": "HOLD", "reason": "No valid agent reports", "confidence": 0}
                else: decision = await self.cio_engine.judge(symbol, features, rep_sum, memory_report, self.macro_regime, client, self.session, lambda s, m, p, c: self._record_token_usage("CIO_Judge", m, p, c))
            
            # 6. 下发决策管线
            await self._process_decision(symbol, decision, features)
            
        except Exception as e: 
            logger.error(f"❌ 组装流水线崩溃 ({symbol}): {e}", exc_info=True)
        finally:
            self.is_thinking[symbol] = False 

    async def _process_decision(self, symbol: str, decision: Dict[str, Any], features: Dict[str, Any]):
        action_str = str(decision.get("action", "HOLD")).upper()
        reason = str(decision.get("reason", "No reason provided"))
        order_type = str(decision.get("order_type", "MARKET")).upper()
        algo_name = str(decision.get("algo_name", "NONE")).upper()
        
        try: confidence = float(decision.get("confidence", 0.0))
        except ValueError: confidence = 0.0
            
        try: limit_price = float(decision.get("limit_price", 0.0))
        except ValueError: limit_price = 0.0
        
        try: algo_duration = int(decision.get("algo_duration", 1800))
        except ValueError: algo_duration = 0
        
        decision_color = "🟢" if action_str == "BUY" else "🔴" if action_str == "SELL" else "⚪"
        curr_price = features.get("current_price", 0.0)
        
        logger.info(
            f"🧠 [ 意识流转译 | 标的: {symbol} ]\n"
            f"   ├─ 潜意识置信度: {confidence}%\n"
            f"   ├─ 逻辑推理回放: 「{reason}」\n"
            f"   └─ 最终神经指令: {decision_color} 执行 {action_str} 协议"
        )
        
        if action_str in ["BUY", "SELL"]:
            # 7. 获取动态风控阈值 (转交 Threshold 器)
            dynamic_threshold, threshold_reason = self.threshold_calculator.calculate(action_str, symbol, features, self.macro_regime, self._get_portfolio())
            logger.info(f"🎛️ [动态风控] {symbol} {action_str} 置信度: {confidence} 发射阈值判定: {dynamic_threshold}% ➔ 归因: [{threshold_reason}]")
            
            if confidence >= dynamic_threshold:
                if curr_price <= 0: 
                    logger.error("❌ 当前价格无效，无法执行交易决策。")
                    return
                port = self._get_portfolio()
                if not port: 
                    logger.error("❌ 无法获取投资组合服务，无法执行交易决策。")
                    return
                
                now = self.context.now_ts

                # 🌟 核心修复：完美注入 positions 和 macro_regime 状态给底层安全检查
                sig_ctx = PreFlightContext(
                    symbol=symbol, 
                    current_time=now, 
                    current_price=curr_price, 
                    action=action_str, 
                    positions=port.global_positions, 
                    features=features
                )
                sig_ctx.macro_regime = self.macro_regime # 动态注入

                passed, reason_rej = await self.compliance_engine.evaluate_post_decision(sig_ctx)
                if not passed: 
                    logger.warning(f"🛡️ [合规拦截] {symbol} {action_str} 信号被海关否决: {reason_rej}")
                    return

                # 通过第二道海关！记录状态，准备发射订单
                self.compliance_engine.record_signal(symbol, now)
                symbol_lot_size = getattr(self.context, 'lot_sizes', {}).get(symbol, 100)
                total_assets = port.global_total_assets if port else (self.max_position_limit * curr_price)
                
                aligned_quantity = self.portfolio_allocator.calculate_shares(
                    symbol=symbol,
                    confidence=confidence,
                    current_price=curr_price,
                    total_assets=total_assets,
                    lot_size=symbol_lot_size
                )
                
                if aligned_quantity <= 0:
                    logger.warning(f"🛡️ [资金调度拦截] {symbol} 凯利公式拒绝批款，驳回本次建仓！")
                    return
                
                rationale_payload = json.dumps({"reason": decision.get("reason"), "features": features}, ensure_ascii=False)
                
                sig = SignalEvent(
                    timestamp=now, source_plugin="AIAgentStrategy", symbol=symbol, action=ActionType.BUY if action_str == "BUY" else ActionType.SELL,
                    suggested_quantity=aligned_quantity, confidence_score=confidence, rationale=rationale_payload,
                    price=round(float(curr_price), 3), order_type=order_type, limit_price=limit_price if order_type == "LIMIT" and limit_price > 0 else round(float(curr_price), 3),
                    algo_name=algo_name, algo_duration=algo_duration
                )
                self.event_bus.publish(sig)
                                
                self.event_bus.publish(AIDecisionEvent(
                    event_id=sig.event_id, timestamp=now, source_plugin="AIAgentStrategy", symbol=symbol,
                    action=action_str, confidence=confidence, original_reasoning=reason, features_json=json.dumps(features, ensure_ascii=False)
                ))
            else:
                logger.info(f"🛡️ [大脑静默拦截] {symbol} {action_str} 意图被否决: 当前置信度 {confidence}% 未达到当前市场环境的动态发射阈值 {dynamic_threshold}%。")
    
    def _record_token_usage(self, sub_source: str, model_name: str, prompt_tokens: int, completion_tokens: int):
        if prompt_tokens > 0 or completion_tokens > 0:
            self.event_bus.publish(AITokenUsageEvent(
                timestamp=self.context.now_ts, source_plugin=f"AIAgentStrategy_{sub_source}", model_name=model_name,
                prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=prompt_tokens + completion_tokens
            ))
        
    def _normalize_ticker(self, ticker: str) -> str:
        """
        【系统提示】格式归一化核心逻辑：
        确保不同来源的标的代码（如 AAPL, 0700.HK）统一转化为网关标准格式（US.AAPL, HK.00700）。
        如果不做归一化，Set 去重将会失效。
        """
        if not ticker:
            return ""
        ticker = str(ticker).strip().upper()
        
        # 已是标准格式直接返回
        if ticker.startswith(("US.", "HK.", "CRYPTO.", "SH.", "SZ.")):
            return ticker
            
        # 港股处理
        if ticker.endswith(".HK"):
            code = ticker.replace(".HK", "").zfill(5)
            return f"HK.{code}"
            
        # 默认处理为美股
        return f"US.{ticker}" 