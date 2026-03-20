import logging
import json
import math
import os
import time
import uuid
import asyncio
from datetime import datetime, timezone
import aiohttp
import yfinance as yf
from typing import List, Dict, Any, Optional, Tuple

import numpy as np
import pandas as pd

# 💡 探员与特征引擎

from src.plugins.tools.alternative_tools import DarkPoolBlockTradeTool, SupplyChainRippleTool, UnusualOptionsScannerTool
from src.plugins.strategies.agents.macro_agents import BlackSwanProphetAgent, CrossAssetArbiterAgent
from src.plugins.strategies.agents.sentient_agents import NarrativeSurferAgent, SentimentHoundAgent
from src.plugins.tools.macro_tools import EconomicCalendarTool, MacroResonanceTool
from src.plugins.tools.research_tools import EarningsConsensusTool, InsiderTradingTool, LocalResearchTool
from src.plugins.tools.smart_money_tools import OptionsOddsTool
from src.plugins.tools.alpha_tools import OrderBookImbalanceTool, ShortSqueezeScannerTool
from src.plugins.strategies.strategy_executor import StrategyExecutor
from src.plugins.tools.narrative_tools import SectorHeatmapTool, WebSearchTool
from src.plugins.strategies.agents.fundamental_agents import EarningsHackerAgent, SmartMoneyTrackerAgent
from src.plugins.risk.rules import LogicPositionRule, MarketTimeRule, MeetingCooldownRule, PreFlightContext, SignalCooldownRule
from src.plugins.domain_ports import IPortfolioService
from src.plugins.strategies.agents.technical_agents import BreakoutSniperAgent, MeanReversionAgent, TrendFollowerAgent

# 🌟 新增：引入武器库基建与异构探员
from src.core.agentic_tools import ToolRegistry

from src.core.component import BaseComponent
from src.plugins.strategies.feature_engine import FeatureEngine

# 🌟 核心引擎事件：底层的绝对真理与物理状态 (注意：已移除了 FillEvent 和 PositionSyncEvent)
from src.core.models import AIDecisionEvent, StockEntity, TickEvent, SignalEvent, ActionType

# 🌟 业务领域事件：高级路由、新闻感知与微服务 RPC 通信
from src.plugins.domain_events import (
    AgentWakeUpEvent, CorporateActionEvent, HistoryDataRequestEvent, MacroRegimeChangeEvent, MarketHistoryEvent, PortfolioRiskEvent, SubscribeRequestEvent, 
    NewsEvent, MemoryQueryRequestEvent, MemoryQueryResponseEvent, TaskScheduleRequestEvent
)

logger = logging.getLogger("AIAgentStrategy")

# ==========================================
# 🌐 国际化双语提示词词典 (CIO Prompts)
# ==========================================
CIO_PROMPTS = {
    "zh": {
        "role": "你是首席投资官 (CIO)。请权衡各大分析师的报告，并做出【最终裁决】。\n🌍 当前宏观气候: [{regime}]\n",
        "regime_bull": "-> 🐂 牛市行情 (BULL_TREND)。保持激进。忽略轻微的 RSI 超买。倾向于 BUY/HOLD。\n",
        "regime_chop": "-> ⚖️ 剧烈震荡 (VOLATILE_CHOP)。遵循均值回归规则。当 RSI < 45 时积极 BUY，当 RSI > 55 时积极 SELL。不要死板地 HOLD，积极捕捉波段！\n",
        "regime_bear": "-> 🐻 股灾预警 (BEAR_CRASH)。严密防守。禁止新的 BUY 建仓。倾向于 SELL/HOLD。\n",
        "regime_trans": "-> 🔄 过渡期 (Transition)。保持谨慎。\n",
        "news_alert": "🚨 突发新闻触发紧急会议！市场波动剧烈。请特别关注 'Sentiment_Hound' 和 'NLP_Decayed_Sentiment' 的情感指标。\n",
        "rules": (
            "\n【铁律 Rules】:\n"
            "1. 若 Trend_Follower 看涨，但 Mean_Reversion_Risk 警告极端 RSI (>75)，请倾向于 HOLD 或 SELL。\n"
            "2. 若 Breakout_Sniper 报告天量资金且顺应趋势，请赋予 BUY 极高的置信度。\n"
            "3. 若 System Memory 警告相似的先前亏损，必须严格服从并覆写为 HOLD。\n\n"
        ),
        "format": (
            "【最高指令】你必须严格输出纯 JSON 格式。'reason' 字段必须使用专业的纯中文撰写，切勿包含英文翻译。\n"
            "输出模板:\n"
            "{\n"
            "  \"action\": \"BUY\"|\"SELL\"|\"HOLD\",\n"
            "  \"reason\": \"<在此处用严谨的纯中文撰写你的综合研判逻辑>\",\n"
            "  \"confidence\": <0-100>,\n"
            "  \"order_type\": \"MARKET\"|\"LIMIT\",\n"
            "  \"limit_price\": <float, 若为 MARKET 则填 0>,\n"
            "  \"algo_name\": \"NONE\"|\"TWAP\",\n"
            "  \"algo_duration\": <整数秒，例如 TWAP 半小时则填 1800>\n"
            "}"
        )
    },
    "en": {
        "role": "You are the Chief Investment Officer (CIO). Weigh analyst reports and make the FINAL call.\n🌍 CURRENT MACRO REGIME: [{regime}]\n",
        "regime_bull": "-> 🐂 BULL Market. Be aggressive. Ignore minor RSI overbought. Favor BUY/HOLD.\n",
        "regime_chop": "-> ⚖️ CHOPPY Market. Mean reversion rules. Actively BUY when RSI < 45 and SELL when RSI > 55. Do NOT just HOLD. Capture swings aggressively!\n",
        "regime_bear": "-> 🐻 CRASH Detected. STRICT DEFENSE. No new BUYs. Lean towards SELL/HOLD.\n",
        "regime_trans": "-> 🔄 Transition period. Be cautious.\n",
        "news_alert": "🚨 EMERGENCY meeting triggered by BREAKING NEWS! The market is highly volatile. Pay special attention to 'Sentiment_Hound' and 'NLP_Decayed_Sentiment' report.\n",
        "rules": (
            "\nRules:\n"
            "1. If Trend_Follower is bullish but Mean_Reversion_Risk warns of extreme RSI (>75), lean towards HOLD or SELL.\n"
            "2. If Breakout_Sniper reports massive volume matching the trend, assign high confidence to BUY.\n"
            "3. If System Memory warns of a previous loss, strictly override to HOLD.\n\n"
        ),
        "format": (
            "【CRITICAL INSTRUCTION】You MUST output strictly in JSON format. The 'reason' field MUST be written in professional English without any translation.\n"
            "Decision Schema:\n"
            "{\n"
            "  \"action\": \"BUY\"|\"SELL\"|\"HOLD\",\n"
            "  \"reason\": \"<write your comprehensive reasoning here>\",\n"
            "  \"confidence\": <0-100>,\n"
            "  \"order_type\": \"MARKET\"|\"LIMIT\",\n"
            "  \"limit_price\": <float, 0 if MARKET>,\n"
            "  \"algo_name\": \"NONE\"|\"TWAP\",\n"
            "  \"algo_duration\": <seconds, e.g., 1800 for 30 minutes if TWAP>\n"
            "}"
        )
    }
}

class AIAgentStrategy(BaseComponent):
    """
    赛博华尔街战略指挥部 (v5.5 - 终端双语回放版)
    架构：Tick闪电驱动 + 异步多智能体集群 + 幕僚长动态路由
    特性：
    1. 🌟 [冷启动对齐屏障] 严格等待宏观气象站的第一帧天气预报，避免 AI 瞎眼撞车。
    2. 🛡️ [拦截矩阵] 三道防线前置过滤，极致节省 Token 并规避 AI 持仓幻觉。
    3. 🛠️ [原子工具] 赋予探员 Function Calling 能力，主动侦察研报与聪明钱。
    4. 🌍 [宏观自适应] 决策逻辑随 VIX/SPY 气象实时漂移。
    5. 🀄 [同传翻译日志] 在控制台提供极致的沉浸式双语监控体验。
    """
    
    def on_init(self) -> None:
        self.watch_list: List[str] = self.context.config.get("system", {}).get("watch_list", ["HK.00700", "HK.03690", "HK.00772"])
        strategy_config = self.context.config.get("plugin_configs", {}).get("AIAgentStrategy", {})
        
        # 🌟 获取系统设定语言，并透传给全局
        self.language = strategy_config.get("language", "zh")
        
        self.model_name = strategy_config.get("model_name", "deepseek-chat")
        self.max_position_limit = strategy_config.get("max_position_limit", 100)
        signal_cooldown = strategy_config.get("signal_cooldown", 60.0)
        meeting_cooldown = max(strategy_config.get("poll_interval", 300), 60.0)
        
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.api_url = "https://api.deepseek.com/chat/completions"
        self.session: Optional[aiohttp.ClientSession] = None
        
        self.feature_engine = FeatureEngine(max_window=20)
        self.latest_features: Dict[str, dict] = {sym: {} for sym in self.watch_list}
        self.is_thinking: Dict[str, bool] = {sym: False for sym in self.watch_list}
        
        # 🌟 专用于存储带有时间戳的情感记忆，为衰减引擎供弹
        self.news_sentiment_memory: Dict[str, List[Dict[str, Any]]] = {sym: [] for sym in self.watch_list}
        self.news_buffer: Dict[str, List[str]] = {sym: [] for sym in self.watch_list}
        
        self.rag_cache: Dict[str, str] = {}
        self.rag_cache_time: Dict[str, float] = {}
        self.api_circuit_breaker_active = False
        
        self._pending_queries: Dict[str, asyncio.Future] = {}
        
        self.last_signal_time: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        self.last_meeting_time: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        # self.meeting_cooldown = max(strategy_config.get("poll_interval", 300), 60.0)
        self.last_news_time: Dict[str, float] = {sym: 0.0 for sym in self.watch_list} # 🌟 新增：专属新闻风暴冷却阀
        
        # 🌟 蓄水池：用于暂存高频并发或冷却期内的突发新闻
        self.news_buffer: Dict[str, List[str]] = {sym: [] for sym in self.watch_list}
        
        self.macro_regime = "MACRO_TRANSITION" # 🌟 新增：存放全局宏观记忆
        
        # 🌟 核心拦截屏障：在收到真实天气前，坚决禁止唤醒大模型
        self._macro_ready = False 
        
        self.is_running = False
        
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        embed_model = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
        self.clean_embed_model = embed_model.replace("models/", "")
        
        # 🌟 初始化弹药库，注册全息感知工具
        self.tool_registry = ToolRegistry()
        self.tool_registry.register(LocalResearchTool(language=self.language))
        self.tool_registry.register(EarningsConsensusTool(language=self.language))
        self.tool_registry.register(OptionsOddsTool(language=self.language))
        self.tool_registry.register(InsiderTradingTool(language=self.language))
        self.tool_registry.register(MacroResonanceTool(language=self.language))
        self.tool_registry.register(WebSearchTool(language=self.language))
        self.tool_registry.register(SectorHeatmapTool(language=self.language))
        self.tool_registry.register(ShortSqueezeScannerTool(language=self.language))
        self.tool_registry.register(EconomicCalendarTool(language=self.language))
        self.tool_registry.register(OrderBookImbalanceTool(language=self.language))
        # 👇 2. 🌟 追加注册：第三梯队另类数据工具
        self.tool_registry.register(UnusualOptionsScannerTool(language=self.language))
        self.tool_registry.register(DarkPoolBlockTradeTool(language=self.language))
        self.tool_registry.register(SupplyChainRippleTool())
        
        self.agents = [
            TrendFollowerAgent(language=self.language),
            MeanReversionAgent(language=self.language),
            BreakoutSniperAgent(language=self.language),
            BlackSwanProphetAgent(language=self.language),
            SentimentHoundAgent(language=self.language),
            EarningsHackerAgent(language=self.language),
            CrossAssetArbiterAgent(language=self.language),
            SmartMoneyTrackerAgent(language=self.language),
            NarrativeSurferAgent(language=self.language)
        ]
        
        # ==========================================
        # 🛡️ 组装本地前置/意向风控矩阵 (The Matrix)
        # ==========================================
        # 防线1：挡在 AI 唤醒前，拦截盘外时间或冷却中的无效跳动，省钱！
        self.pre_inference_rules = [
            MarketTimeRule(),
            MeetingCooldownRule(meeting_cooldown, self.last_meeting_time)
        ]
        
        # 防线2：挡在信号发出前，防范 AI 产生“持仓幻觉”或频繁发单！
        self.pre_signal_rules = [
            MarketTimeRule(), # 🌟 核心修复：信号发射前增加时段双重校验兜底
            SignalCooldownRule(signal_cooldown, self.last_signal_time),
            LogicPositionRule(self.max_position_limit)
        ]

        
    # ==========================================
    # 🔍 动态寻址自愈机制 (Lazy Service Locator)
    # ==========================================
    def _get_portfolio(self) -> Optional[Any]:
        """动态寻找系统中活跃的资管网关，防范生命周期时序错位"""
        if self.context.portfolio is not None:
            return self.context.portfolio
            
        if hasattr(self.context, 'plugins'):
            for plugin in self.context.plugins.values():
                # 🌟 严谨的接口校验：检查对象是否实现了 IPortfolioService 协议
                if isinstance(plugin, IPortfolioService):
                    self.context.portfolio = plugin
                    logger.info("🔧 [动态自愈] AI 战略内阁已自动寻址并挂载资管网关 (IPortfolioService)！")
                    return plugin
        return None

    @property
    def positions(self) -> Dict[str, int]:
        """
        🌟 【核心重构：安全降级直读】
        通过抽象接口读取聚合仓位。如果资管插件离线/未挂载，则静默返回空字典。
        """
        portfolio = self._get_portfolio()
        if portfolio is not None:
            return portfolio.global_positions
        else:
            # 仅做 DEBUG 提醒，防刷屏
            logger.debug("⚠️ 资管网关 (IPortfolioService) 未挂载，暂无可用底仓数据。")
            return {}

    async def startup(self) -> None:
        if not self.api_key:
            logger.error("🚨 致命错误：未配置 DEEPSEEK_API_KEY，AI 大脑将被永久锁定。")
            return
            
        self.is_running = True
        self.session = aiohttp.ClientSession()
        
        # 仅订阅与 AI 决策强相关的事件，不再订阅 Fill 和 PositionSync
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history)
        self.event_bus.subscribe(NewsEvent, self.on_news_received)
        self.event_bus.subscribe(MemoryQueryResponseEvent, self.on_memory_query_response)
        self.event_bus.subscribe(MacroRegimeChangeEvent, self.on_macro_change) 
        self.event_bus.subscribe(AgentWakeUpEvent, self.on_agent_wakeup) # 🌟 监听闹钟
        self.event_bus.subscribe(CorporateActionEvent, self.on_corporate_action)
        self.event_bus.subscribe(PortfolioRiskEvent, self.on_portfolio_risk) # 🌟 挂载对冲保护伞
        
        logger.info(f"🤖 AI 战略内阁已就绪 (接口直读版) | 模型: {self.model_name}")
        
        await asyncio.sleep(1.0)
        
        for sym in self.watch_list:
            self.event_bus.publish(HistoryDataRequestEvent(
                timestamp=self.context.now_ts,
                source_plugin="AIAgentStrategy",
                symbol=sym, timeframe="5M", limit=100
            ))
            
        self.event_bus.publish(SubscribeRequestEvent(
            source_plugin="AIAgentStrategy", 
            timestamp=self.context.now_ts,
            symbols=self.watch_list
        ))
        
        # 🌟 核心升维：启动第三维“日历驱动”雷达
        asyncio.create_task(self._init_calendar_and_scheduler())

    async def shutdown(self) -> None:
        self.is_running = False
        if self.session and not self.session.closed:
            await self.session.close()
        logger.info("🤖 AI 战略内阁下线。")
        
    # ==========================================
    # ☂️ 自动对冲保护伞 (Hedging Advisor)
    # ==========================================
    async def on_portfolio_risk(self, event: PortfolioRiskEvent) -> None:
        """
        [自动对冲机制] 监控全域风险，若 VaR 占比过高，自动呼叫 SQQQ 实施物理对冲
        """
        var_ratio = event.var_ratio
        hedge_threshold = 0.08 # 超过 8% 触发硬对冲
        
        if var_ratio > hedge_threshold:
            hedge_symbol = "US.SQQQ" 
            now = self.context.now_ts
            
            # 安全冷却：1小时内只发一次对冲信号，防止反复轰炸
            if now - self.last_signal_time.get(hedge_symbol, 0) < 3600:
                return
                
            self.last_signal_time[hedge_symbol] = now
            
            logger.error(f"🚨 [自动对冲伞触发] 检测到组合 VaR ({var_ratio*100:.2f}%) 超过危险阈值 ({hedge_threshold*100:.2f}%)！")
            
            # 发射对冲信号：买入 SQQQ，交给 KellySizer 进行合理缩放，但给予 100% 极高置信度
            sig = SignalEvent(
                timestamp=now,
                source_plugin="AIAgentStrategy",
                symbol=hedge_symbol,
                action=ActionType.BUY,
                suggested_quantity=100, 
                confidence_score=100.0, 
                rationale=f"Systematic Hedge Triggered. Portfolio VaR reached {var_ratio*100:.2f}%. Buying Inverse ETF.",
                price=0.0, 
                order_type="MARKET",
                algo_name="NONE"
            )
            self.event_bus.publish(sig)
            logger.warning(f"☂️ [保护伞开启] 已紧急向总线发射 {hedge_symbol} 做多信号，执行防崩盘硬对冲！")
    
    # ==========================================
    # 📅 第三维：日历雷达与时空规划引擎
    # ==========================================
    async def _init_calendar_and_scheduler(self):
        """系统冷启动时扫描全域财报日历，向调度中心挂载未来时空任务"""
        logger.info("📅 [幕僚长调度] 正在扫描全网财报日历，部署战略级时空任务...")
        
        for sym in self.watch_list:
            # 🌟 核心修复：物理拦截宏观指数与宽基 ETF，它们没有财报，防止 yfinance 误报 delisted 错误
            if "^" in sym or sym.endswith("SPY") or sym.endswith("QQQ"):
                continue
            try:
                # 兼容 yfinance 格式
                yf_sym = sym.split(".")[-1] if sym.startswith("US.") else f"{sym.split('.')[-1].lstrip('0').zfill(4)}.HK"
                
                def fetch_date():
                    tk = yf.Ticker(yf_sym)
                    dates = tk.earnings_dates
                    if dates is not None and not dates.empty:
                        now_utc = pd.Timestamp.now(tz='UTC')
                        future = dates[dates.index > now_utc].sort_index()
                        if not future.empty:
                            return future.index[0].timestamp()
                    return None
                
                earnings_ts = await asyncio.to_thread(fetch_date)
                
                if earnings_ts:
                    earnings_dt = datetime.fromtimestamp(earnings_ts)
                    logger.info(f"📡 [日历雷达] 锁定 {sym} 下次财报日: {earnings_dt.strftime('%Y-%m-%d %H:%M')}")
                    
                    # 提前 24 小时将财报黑客唤醒 (执行 Phase 1: 查阅研报与期权异动)
                    pre_earnings_ts = earnings_ts - 86400
                    delay = pre_earnings_ts - self.context.now_ts
                    
                    if delay > 0:
                        self.event_bus.publish(TaskScheduleRequestEvent(
                            timestamp=self.context.now_ts,
                            source_plugin="AIAgentStrategy",
                            agent_name="Earnings_Hacker",
                            symbol=sym,
                            delay_seconds=delay,
                            context_data={
                                "phase": "pre_earnings", 
                                "track_day": 0, 
                                "target_date": str(earnings_dt.date())
                            }
                        ))
                        hours, rem = divmod(delay, 3600)
                        logger.info(f"⏰ [时空规划] 已成功向调度舱下达指令：【{int(hours)}小时后】强行唤醒财报黑客侦查 {sym} 赔率！")
            except Exception as e:
                logger.debug(f"⚠️ 获取 {sym} 财报日历阻断: {e}")

    # ==========================================
    # ⚡ 神经元 1：感知与触发层
    # ==========================================
    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if symbol not in self.watch_list: return
            
        latest = event.entity
        if latest.price <= 0: return
            
        features = self.feature_engine.push_and_extract(latest)
        if not features: return
            
        features["current_price"] = latest.price
        self.latest_features[symbol] = features
        
        if self.is_thinking.get(symbol, False): return 
        
        # 🌟 核心屏障：宏观雷达未就绪前，只存数据，决不唤醒大模型瞎推理
        if not getattr(self, '_macro_ready', False):
            return
            
        # 🌟 核心升级：接入 context.now_ts 全局时钟，完全免疫操作系统时间，支持历史回测！
        now = self.context.now_ts
        ctx = PreFlightContext(symbol, now)
        for rule in self.pre_inference_rules:
            rule.evaluate(ctx)
            if ctx.is_rejected: 
                # 被规则管线拦截，静默返回，大模型继续休眠
                return
            
        # 🌟 Tick 唤醒时，检查蓄水池是否有积压的新闻一并带上！
        has_news = False
        if self.news_buffer.get(symbol):
            # 最多取最新5条防止超长
            batch = self.news_buffer[symbol][-5:]
            self.news_buffer[symbol].clear()
            features["Latest_News"] = "\n".join(batch)
            has_news = True
            logger.info(f"🌊 [{symbol}] Tick触发冲水，携带 {len(batch)} 条积压新闻进入分析。")
            
        self.last_meeting_time[symbol] = now
        self.is_thinking[symbol] = True
        
        logger.info(f"🧠 [{symbol}] 行情跃动且通过唤醒防线！唤醒 DeepSeek 探员...")
        asyncio.create_task(self._think_and_act(symbol, features.copy(), has_news=has_news))

    async def on_news_received(self, event: NewsEvent) -> None:
        symbol = event.symbol
        if symbol not in self.watch_list: return
        
        features = self.latest_features.get(symbol, {})
        
        # 🌟 缓存新闻文本供 LLM 阅读
        time_str = datetime.fromtimestamp(event.published_ts).strftime('%H:%M')
        self.news_buffer[symbol].append(f"[{time_str}] {event.title} - {event.content}")
                
        # 🌟 并入情感衰减记忆库
        self.news_sentiment_memory[symbol].append({
            "ts": event.published_ts,
            "score": getattr(event, 'sentiment_score', 0.0),
            "title": event.title
        })
        
        # 🌟 核心屏障同样适用于新闻突发通道
        if not getattr(self, '_macro_ready', False): return
        
        # AI 正在思考，或者距离上次突发新闻不到 60 秒 -> 静默蓄水
        now = self.context.now_ts
        if self.is_thinking.get(symbol, False) or (now - self.last_news_time.get(symbol, 0) < 60.0):
            logger.debug(f"💧 [{symbol}] 新闻已存入蓄水池待批处理。")
            return
        
        ctx = PreFlightContext(symbol, now)
        for rule in self.pre_inference_rules:
            if isinstance(rule, MarketTimeRule):
                rule.evaluate(ctx)
                if ctx.is_rejected:
                    return
                
        # 🌟 冲水：释放蓄水池触发 AI
        batch = self.news_buffer[symbol][-5:]
        self.news_buffer[symbol].clear()
        
        self.last_news_time[symbol] = now
        self.last_meeting_time[symbol] = self.context.now_ts
        self.is_thinking[symbol] = True
        
        features_copy = features.copy()
        features_copy["Latest_News"] = "\n".join(batch)
        
        logger.info(f"🚨 [{symbol}] 接收突发新闻，启动紧急分析局...")
        asyncio.create_task(self._think_and_act(symbol, features_copy, has_news=True))

    async def on_market_history(self, event: MarketHistoryEvent):
        if event.symbol not in self.watch_list: return
        logger.info(f"🚀 [装填完成] {event.symbol} 接收到 {len(event.data)} 根历史K线，灌入引擎。")
        self.feature_engine.bulk_load(event.symbol, event.data)
        
        if event.data:
            latest_mock_tick = StockEntity(
                timestamp=event.data[-1].get("timestamp", 0),
                symbol=event.symbol,
                price=event.data[-1].get("close_price", 0.0),
                volume=event.data[-1].get("volume", 0),
            )
            features = self.feature_engine.push_and_extract(latest_mock_tick)
            if features:
                features["current_price"] = latest_mock_tick.price
                self.latest_features[event.symbol] = features

    # ==========================================
    # 📡 RPC 响应捕获器
    # ==========================================
    async def on_memory_query_response(self, event: MemoryQueryResponseEvent) -> None:
        corr_id = event.correlation_id
        future = self._pending_queries.pop(corr_id, None)
        if future and not future.done():
            future.set_result(event)
            
    async def on_macro_change(self, event: MacroRegimeChangeEvent) -> None:
        """接收并记忆宏观气象"""
        self.macro_regime = event.new_regime
        # 🌟 核心解锁：收到第一帧确切的宏观天气后，永久解除对齐屏障！
        if not getattr(self, '_macro_ready', False):
            self._macro_ready = True
            logger.info("🔓 [对齐屏障解除] 宏观基准数据已就绪，AI 大脑正式接管市场事件流！")
        logger.warning(f"🌍 [大脑感知] 全局宏观气候已同步: {event.new_regime}")
        
    async def on_corporate_action(self, event: CorporateActionEvent) -> None:
        """
        处理除权除息与拆合股事件
        将事件下发给特征引擎进行历史 K 线前复权，并清洗局部记忆防止幻觉。
        """
        # 1. 物理清洗底层特征引擎
        self.feature_engine.apply_corporate_action(event)
        
        # 2. 清理最新的特征缓存，迫使下个 Tick 重新提取最新指标
        if event.symbol in self.latest_features:
            self.latest_features[event.symbol].clear()
            
        action_name = "拆合股" if event.action_type == "SPLIT" else "派发股息"
        logger.warning(f"🌟 [AI 大脑] 已接收 {event.symbol} {action_name} 事件，完成局部记忆清洗以防暴跌幻觉。")
        
    # ==========================================
    # ⏰ 神经元 1.5：时空唤醒接管 (长周期追踪)
    # ==========================================
    async def on_agent_wakeup(self, event: AgentWakeUpEvent):
        """处理调度引擎打来的定时唤醒电话"""
        symbol = event.symbol
        agent_name = event.agent_name
        
        logger.warning(f"⏰ [幕僚长调度] 接收到时空调度引擎唤醒指令！强行拉起目标探员: {agent_name} ({symbol})")
        
        target_agent = next((a for a in self.agents if a.name == agent_name), None)
        if not target_agent:
            logger.error(f"❌ 找不到名为 {agent_name} 的特种探员，唤醒失败！")
            return
            
        features = self.latest_features.get(symbol, {}).copy()
        # 🌟 将沉睡前大脑的记忆无损注射回当前语境
        features["WakeUp_Memory_Context"] = event.context_data 
        
        # 绕过 Tick 和 News，强行发车独立分析流
        asyncio.create_task(self._think_and_act_standalone(target_agent, symbol, features))

    async def _think_and_act_standalone(self, agent, symbol: str, features: Dict[str, Any]):
        """独立运行被唤醒的探员任务"""
        self.is_thinking[symbol] = True
        if self.session is None:
            logger.error("🚨 HTTP 会话未初始化，无法执行探员任务！")
            self.is_thinking[symbol] = False
            return
        try:
            # 🌟 同步替换
            res = await StrategyExecutor.run_agent(
                agent=agent,
                symbol=symbol,
                features=features,
                api_url=self.api_url,
                api_key=self.api_key,
                model_name=self.model_name,
                session=self.session,
                tool_registry=self.tool_registry,
                token_tracker=lambda p, c, m: getattr(self, "_record_token_usage", lambda *args: None)(agent.name, m, p, c)
            )
            logger.info(f"📝 [{agent.name}] 跨周期报告: {res[1]}")
            # 🌟 解析探员返回的意图 (Intent Return)
            if len(res) == 3 and res[2] and res[2].get("action") == "SCHEDULE_WAKEUP":
                self.event_bus.publish(TaskScheduleRequestEvent(
                    timestamp=self.context.now_ts, source_plugin="AIAgentStrategy",
                    agent_name=agent.name, symbol=symbol,
                    delay_seconds=res[2]["delay_seconds"], context_data=res[2]["context_data"]
                ))
        except Exception as e:
            logger.error(f"❌ 独立唤醒任务崩溃 ({symbol}): {e}", exc_info=True)
        finally:
            self.is_thinking[symbol] = False
            
    # ==========================================
    # 🧠 神经元 2 & 3：执行层与调度层
    # ==========================================
    async def _think_and_act(self, symbol: str, features: Dict[str, Any], has_news=True):
        try:
            # 🌟 数据注入 (Data Injection)：将运行时环境数据塞给特征字典，避免污染 Agent
            features["current_ts"] = self.context.now_ts
            features["buying_power"] = getattr(self._get_portfolio(), "global_buying_power", 0.0)
            features["Macro_Regime"] = self.macro_regime # 🌟 新增：将宏观天气作为特征直接注入给所有底层探员！
            
            # 🌟 【降维对齐】NLP 情感的物理衰减积分 (Decay Factor) 🌟
            half_life = 3600 * 2  # 新闻半衰期为 2 小时 (7200秒)
            decay_rate = math.log(2) / half_life
            total_sentiment = 0.0
            valid_memory = []
            
            for news_item in self.news_sentiment_memory.get(symbol, []):
                age_seconds = features["current_ts"] - news_item["ts"]
                if age_seconds < 3600 * 24 * 3: # 丢弃超过 3 天的老新闻，防止内存无限胀大
                    weight = math.exp(-decay_rate * max(0, age_seconds))
                    total_sentiment += news_item["score"] * weight
                    valid_memory.append(news_item)
                    
            self.news_sentiment_memory[symbol] = valid_memory
            features["NLP_Decayed_Sentiment"] = round(total_sentiment, 3)
            # 🌟 此时 features 里已完美融合连续的量价与离散衰减的 NLP 情绪
            
            decision = await self._conduct_swarm_meeting(symbol, features)
            await self._process_decision(symbol, decision, features)
        except Exception as e:
            logger.error(f"❌ 内阁会议崩溃 ({symbol}): {e}", exc_info=True)
        finally:
            self.is_thinking[symbol] = False 

    async def _conduct_swarm_meeting(self, symbol: str, features: dict) -> dict:
        if self.session is None:
            logger.error("🚨 HTTP 会话未初始化，无法执行探员任务！")
            return {"action": "HOLD", "reason": "HTTP session not initialized"}
        active_agents = [a for a in self.agents if a.should_wake_up(symbol, features)]
        if not active_agents:
            logger.warning(f"⚠️ [{symbol}] 没有专家接单，会议强制流会。")
            return {"action": "HOLD", "reason": "No agent awakened"}

        # 🌟 核心替换：使用 StrategyExecutor 执行器统一调度，解耦基类
        tasks: List[Any] = [
            StrategyExecutor.run_agent(
                agent=agent,
                symbol=symbol,
                features=features,
                api_url=self.api_url,
                api_key=self.api_key,
                model_name=self.model_name,
                session=self.session,
                tool_registry=self.tool_registry,
                # getattr 保护防崩溃，完美适配您的审计账单功能
                token_tracker=lambda p, c, m, a=agent: getattr(self, "_record_token_usage", lambda *args: None)(a.name, m, p, c)
            )
            for agent in active_agents
        ]
        
        # 🌟 核心替换：使用全新的 RAG 痛觉提取器代替旧的 retrieve 方法！
        tasks.append(self._build_rag_memory_context(symbol))
        meeting_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        memory_report = meeting_results[-1]
        if isinstance(memory_report, Exception) or memory_report is None:
            memory_report = "无相关历史交易损失警告。"
        elif not isinstance(memory_report, str):
            memory_report = str(memory_report)
                
        analyst_results = meeting_results[:-1]
        reports_summary = []
        for result in analyst_results:
            # 🌟 类型收窄：彻底过滤掉 Exception 和非 Tuple 结构，完美消除 Pylance 报错
            if isinstance(result, Exception) or not isinstance(result, tuple): 
                continue
            # 🌟 兼容性解析：探员现在可以返回意图对象 (Intent Object)
            if len(result) == 3:
                agent_name, report, intent = result
                # 幕僚长代为执行意图
                if intent and intent.get("action") == "SCHEDULE_WAKEUP":
                    self.event_bus.publish(TaskScheduleRequestEvent(
                        timestamp=self.context.now_ts,
                        source_plugin="AIAgentStrategy",
                        agent_name=agent_name,
                        symbol=symbol,
                        delay_seconds=intent.get("delay_seconds", 86400),
                        context_data=intent.get("context_data", {})
                    ))
            elif len(result) == 2:
                agent_name, report = result
            else:
                continue
            
            # 🌟 越级特权拦截区
            if "<VETO_EXECUTED>" in str(report).upper():
                logger.warning(f"🛑 [{agent_name}] 触发一票否决！")
                clean = report.replace("<VETO_EXECUTED>", "").strip()
                return {"action": "HOLD", "reason": f"VETO by {agent_name}: {clean}", "confidence": 100}
                
            if "<STRONG_OVERRIDE_BUY>" in str(report).upper():
                logger.warning(f"🚀 [{agent_name}] 触发越权做多！")
                clean = report.replace("<STRONG_OVERRIDE_BUY>", "").strip()
                return {"action": "BUY", "reason": f"OVERRIDE BUY by {agent_name}: {clean}", "confidence": 95}

            if "<STRONG_OVERRIDE_SELL>" in str(report).upper():
                logger.warning(f"💥 [{agent_name}] 触发越权做空！")
                clean = report.replace("<STRONG_OVERRIDE_SELL>", "").strip()
                return {"action": "SELL", "reason": f"OVERRIDE SELL by {agent_name}: {clean}", "confidence": 95}
            
            reports_summary.append(result)
        
        # 🌟 获取新闻标识，提交 CIO 最终裁决
        has_news = bool(features.get('Latest_News'))
        
        # 🌟 核心注入：基于字典解析，构建纯净单语种 CIO Prompt
        t = CIO_PROMPTS.get(self.language, CIO_PROMPTS["zh"])
        system_prompt = t["role"].format(regime=self.macro_regime)
        
        regime_key = "regime_trans"
        if self.macro_regime == "BULL_TREND": regime_key = "regime_bull"
        elif self.macro_regime == "VOLATILE_CHOP": regime_key = "regime_chop"
        elif self.macro_regime == "BEAR_CRASH": regime_key = "regime_bear"
        
        system_prompt += t[regime_key]
        
        if has_news:
            system_prompt += t["news_alert"]
            
        system_prompt += t["rules"]
        system_prompt += t["format"]

        debate = ""
        for res in reports_summary:
            if not res or len(res) < 2: continue
            debate += f"[{res[0]}]: {res[1]}\n\n"
            
        user_prompt = f"Asset: {symbol}\n{debate}\n[Memory]: {memory_report}"
        
        # 调用大模型执行物理裁决
        resp = await self._pure_llm_call(system_prompt, user_prompt, require_json=True)
        
        try:
            content = resp.replace("```json", "", 1)
            if content.endswith("```"): 
                content = content[::-1].replace("```", "", 1)[::-1]
            return json.loads(content.strip())
        except Exception:
            return {"action": "HOLD", "reason": "CIO JSON Parsing Crash", "confidence": 0}

    async def _pure_llm_call(self, system_prompt: str, user_prompt: str, require_json: bool = False) -> str:
        if not self.session: return '{"action": "HOLD"}'

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model_name,
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            "temperature": 0.1,
            "response_format": {"type": "json_object"} if require_json else None
        }
        
        payload = {k: v for k, v in payload.items() if v is not None}

        try:
            async with self.session.post(self.api_url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                if resp.status != 200:
                    err = await resp.text()
                    return f'{{"action": "HOLD", "reason": "API Error: {resp.status} - {err}"}}'
                data = await resp.json()
                # 🌟 新增：精准捕获 CIO 大脑的算力消耗
                usage = data.get("usage", {})
                p_tokens = usage.get("prompt_tokens", 0)
                c_tokens = usage.get("completion_tokens", 0)
                # if p_tokens > 0 or c_tokens > 0:
                #     from src.plugins.domain_events import AITokenUsageEvent
                #     self.event_bus.publish(AITokenUsageEvent(
                #         timestamp=self.context.now_ts, source_plugin="AIAgentStrategy",
                #         model_name=self.model_name, prompt_tokens=p_tokens,
                #         completion_tokens=c_tokens, total_tokens=p_tokens+c_tokens
                #     ))
                self._record_token_usage("CIO_Judge", self.model_name, p_tokens, c_tokens)
                return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            err_type = type(e).__name__
            return f'{{"action": "HOLD", "reason": "Network Error [{err_type}]", "confidence": 0}}'
        
    def _calculate_dynamic_threshold(self, action: str, symbol: str, features: Dict[str, Any]) -> Tuple[float, str]:
        """
        [高级动态风控] 计算大模型决策的自适应置信度阈值 (Macro-Adaptive Confidence Threshold)
        
        【规则设计原则 (Factors Considered)】
        1. 宏观气候基准 (Macro Regime Baseline): 
           - BULL_TREND (牛市): 顺势而为，放宽做多标准 (BUY 60%)，收紧做空标准 (SELL 85%)。
           - BEAR_CRASH (股灾): 防御优先，极度收紧做多 (BUY 85%)，放宽做空逃生 (SELL 60%)。
           - VOLATILE_CHOP (震荡): 维持中性标准 (70%)。
           
        2. 微观波动率惩罚 (Micro Volatility Penalty):
           - 如果标的正在剧烈震荡（如 VIX 飙升或近期 ATR 放量），市场充满噪音。
           - 动作：全局阈值上调 +5.0%，要求大模型给出更高的确定性才开火。
           
        3. 突发催化剂奖励 (News Catalyst Reward):
           - 如果刚刚截获了突发新闻，这意味着存在右侧动量驱动。
           - 动作：全局阈值下调 -5.0%，鼓励系统积极抢筹或抢跑。
           
        4. 账户健康度防御 (Portfolio Health Defense):
           - 当账户现金耗尽（购买力不足总资产 20%），说明仓位已重。
           - 动作：全局阈值上调 +5.0%，极度克制新开仓，防止倒在黎明前。
        """
        base_threshold = 70.0
        threshold = base_threshold
        reasons = [f"基准({base_threshold}%)"]
        
        # --- 因子 1: 宏观气候基准 ---
        if self.macro_regime == "BULL_TREND":
            if action == "BUY":
                threshold = 60.0
                reasons.append("牛市做多(降至60%)")
            else:
                threshold = 85.0
                reasons.append("牛市做空(升至85%)")
        elif self.macro_regime == "BEAR_CRASH":
            if action == "BUY":
                threshold = 85.0
                reasons.append("熊市做多(升至85%)")
            else:
                threshold = 60.0
                reasons.append("熊市做空(降至60%)")
        else:
            reasons.append(f"震荡/混沌态(维持{base_threshold}%)")
            
        # --- 因子 2: 微观波动率惩罚 ---
        # 🌟 修复：FeatureEngine 输出的 Volatility_10_Pct 已经是百分制数字 (如 5.5 表示 5.5%)
        volatility = features.get("Volatility_10_Pct", 0.0) 
        if volatility > 5.0:
            threshold += 5.0
            reasons.append(f"高波动惩罚(+5%)")
            
        # --- 因子 3: 突发催化剂奖励 ---
        has_news = bool(features.get("Latest_News"))
        if has_news:
            threshold -= 5.0
            reasons.append("突发新闻奖励(-5%)")
            
        # --- 因子 4: 账户健康度防御 ---
        portfolio = self._get_portfolio()
        if portfolio:
            total_assets = getattr(portfolio, "global_total_assets", 1.0)
            buying_power = getattr(portfolio, "global_buying_power", 1.0)
            if total_assets > 0 and (buying_power / total_assets) < 0.2:
                threshold += 5.0
                reasons.append("购买力告急防御(+5%)")
                
        # --- 终极边界约束 (Clamp) ---
        final_threshold = max(50.0, min(threshold, 95.0))
        if final_threshold != threshold:
            reasons.append(f"边界约束({threshold}%->{final_threshold}%)")
            
        return final_threshold, " | ".join(reasons)

    # ==========================================
    # 🎯 神经元 4：决策解析与信号发射 (黑板直读)
    # ==========================================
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
        
        algo_log = f" [冰山模式: {algo_name}]" if algo_name != "NONE" else ""
        
        # 🌟 动态拼接日志，将中英双语同传加入控制台显示
        log_msg = (
            f"🧠 [ 意识流转译 | 标的: {symbol} ]\n"
            f"   ├─ 潜意识置信度: {confidence}%\n"
            f"   ├─ 逻辑推理回放: 「{reason}」\n"
            f"   └─ 最终神经指令: {decision_color} 执行 {action_str} 协议"
        )
        
        logger.info(log_msg)
        
        # 🌟 核心升级：拆分判断，增加拦截日志与动态阈值预留
        # base_threshold = 70.0
        
        if action_str in ["BUY", "SELL"]:
            # 🌟 核心升级：获取计算结果与完整归因链路
            dynamic_threshold, threshold_reason = self._calculate_dynamic_threshold(action_str, symbol, features)
                        
            # 🌟 新增：高亮打印当前动态阈值的核算过程，永久记录入日志供复盘
            logger.info(f"🎛️ [动态风控] {symbol} {action_str} 发射阈值判定: {dynamic_threshold}% ➔ 归因: [{threshold_reason}]")
            
            if confidence >= dynamic_threshold:
                if curr_price <= 0: return
                                
                port = self._get_portfolio()
                if not port: 
                    logger.error("🛑 资管网关离线，拦截信号上报。")
                    return
                
                curr_price = round(float(curr_price), 3)
                
                # 🌟 运行防线2：信号意向拦截 (依靠规则引擎接管所有的条件计算)
                now = self.context.now_ts
                sig_ctx = PreFlightContext(symbol, now, action=action_str, positions=port.global_positions)
                for rule in self.pre_signal_rules:
                    rule.evaluate(sig_ctx)
                    if sig_ctx.is_rejected:
                        logger.info(f"🛑 [内务拦截] {symbol} | {sig_ctx.reject_reason}")
                        return

                self.last_signal_time[symbol] = now
                
                symbol_lot_size = getattr(self.context, 'lot_sizes', {}).get(symbol, 100)
                aligned_quantity = max(1, round(self.max_position_limit / symbol_lot_size)) * symbol_lot_size
                
                rationale_payload = json.dumps({
                    "reason": decision.get("reason"), 
                    "features": features
                }, ensure_ascii=False)
                
                sig = SignalEvent(
                    timestamp=self.context.now_ts,
                    source_plugin="AIAgentStrategy",
                    symbol=symbol,
                    action=ActionType.BUY if action_str == "BUY" else ActionType.SELL,
                    suggested_quantity=aligned_quantity,
                    confidence_score=confidence,
                    rationale=rationale_payload,
                    price=curr_price,
                    order_type=order_type,
                    limit_price=limit_price if order_type == "LIMIT" and limit_price > 0 else curr_price,
                    algo_name=algo_name,
                    algo_duration=algo_duration
                )
                self.event_bus.publish(sig)
                                
                # 🌟 核心修复：发射 AIDecisionEvent，将大模型的思考过程刻录进海马体！
                # 强制令其 event_id 与 SignalEvent 保持一致，以便后续真实成交时顺藤摸瓜找到这条记忆。
                decision_evt = AIDecisionEvent(
                    event_id=sig.event_id,
                    timestamp=self.context.now_ts,
                    source_plugin="AIAgentStrategy",
                    symbol=symbol,
                    action=action_str,
                    confidence=confidence,
                    original_reasoning=reason,
                    features_json=json.dumps(features, ensure_ascii=False)
                )
                self.event_bus.publish(decision_evt)
                # 🌟 发射成功时，也把阈值打印出来，方便复盘
                logger.warning(f"🚀 [信号出膛] {symbol} {action_str} {aligned_quantity}股已进入风控管线！(置信度 {confidence}% >= 动态阈值 {dynamic_threshold}%)")
            else:
                # 🛡️ 新增：防盲区拦截日志，精确暴露死因
                logger.info(f"🛡️ [大脑静默拦截] {symbol} {action_str} 意图被否决: 当前置信度 {confidence}% 未达到当前市场环境的动态发射阈值 {dynamic_threshold}%。")
  
    async def _get_embedding_rest(self, text: str) -> Optional[np.ndarray]:
        if not self.gemini_api_key: return None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.clean_embed_model}:embedContent?key={self.gemini_api_key}"
        payload = {"model": f"models/{self.clean_embed_model}", "content": {"parts": [{"text": text}]}}
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    data = await resp.json()
                    # 🌟 核心新增：捕获 Embedding 向量模型的 Token 消耗
                    # Gemini 的 Embed API 通常返回 usageMetadata，DeepSeek 则返回 usage
                    usage = data.get("usageMetadata", data.get("usage", {}))
                    total_tokens = usage.get("totalTokenCount", usage.get("total_tokens", 0))
                    
                    # 兜底算法：如果极个别 API 没返回精确值，按 1 Token ≈ 4 字符粗略估算
                    if total_tokens == 0:
                        total_tokens = len(text) // 4
                        
                    if total_tokens > 0:
                        # from src.plugins.domain_events import AITokenUsageEvent
                        # self.event_bus.publish(AITokenUsageEvent(
                        #     timestamp=self.context.now_ts,
                        #     source_plugin="AIAgentStrategy",
                        #     model_name="gemini-embedding-001", # 此处可填您配置的 embedding 模型名称
                        #     prompt_tokens=total_tokens,
                        #     completion_tokens=0,
                        #     total_tokens=total_tokens
                        # ))
                        # RAG 的 Embedding 只算作 Prompt Token，没有 Completion
                        self._record_token_usage("RAG_Embedding", "gemini-embedding-001", total_tokens, 0)
                        
                    if 'embedding' in data and 'values' in data['embedding']:
                        return np.array(data['embedding']['values'], dtype=np.float32)
                    elif 'error' in data:
                        if data['error'].get('code') == 429 or data['error'].get('status') == 'RESOURCE_EXHAUSTED':
                            self.api_circuit_breaker_active = True
                        return None
            except Exception as e:
                return None
            
    # 🌟 核心防阻塞重构：抽离纯 CPU 计算的 Numpy 矩阵点积，放入后台线程！
    @staticmethod
    def _find_best_match(current_vector: np.ndarray, rows: list) -> Tuple[float, str, float]:
        best_similarity, best_lesson, best_pnl = -1.0, "", 0.0
        norm_curr = np.linalg.norm(current_vector)
        if norm_curr == 0: 
            return -1.0, "", 0.0

        for row in rows:
            lesson = row.get("lesson_extracted")
            blob = row.get("lesson_embedding")
            pnl = row.get("pnl_percentage", 0.0)
            
            if not blob or not lesson or lesson == "No lesson": 
                continue
                
            try:
                past_vector = np.frombuffer(blob, dtype=np.float32)
                # 🛡️ 异常防御：数据库维度与当前 Embedding 模型维度必须一致
                if current_vector.shape != past_vector.shape: 
                    continue
                
                norm_past = np.linalg.norm(past_vector)
                if norm_past == 0: 
                    continue
                    
                similarity = np.dot(current_vector, past_vector) / (norm_curr * norm_past)
                if similarity > best_similarity and similarity > 0.82:
                    best_similarity = float(similarity)
                    best_lesson = str(lesson)
                    best_pnl = float(pnl)
            except Exception:
                continue

        return best_similarity, best_lesson, best_pnl  
    
    def _record_token_usage(self, sub_source: str, model_name: str, prompt_tokens: int, completion_tokens: int):
        """🌟 统一收口所有的 Token 计费逻辑，保持业务纯净"""
        from src.plugins.domain_events import AITokenUsageEvent
        if prompt_tokens > 0 or completion_tokens > 0:
            self.event_bus.publish(AITokenUsageEvent(
                timestamp=self.context.now_ts,
                source_plugin=f"AIAgentStrategy_{sub_source}",
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens
            ))
            
    async def _build_rag_memory_context(self, symbol: str) -> str:
        """
        🧠 痛觉记忆提取器 (RAG Memory Builder)
        在 CIO 做决策前，去数据库检索该股票的血泪教训。
        """
        memory_context = "无相关历史交易损失警告。" if self.language == "zh" else "No relevant historical trading loss warnings."
        
        # 1. 动态寻址数据库管理器 (兼容现有的 DataRecorder 架构)
        db_manager = None
        if hasattr(self.context, 'plugins'):
            for plugin in self.context.plugins.values():
                # 寻找挂载了 db_manager 的数据刻录机
                if hasattr(plugin, 'db_manager'):
                    db_manager = plugin.db_manager
                    break
                    
        if not db_manager or not hasattr(db_manager, 'fetch_rag_lessons'):
            return memory_context
            
        try:
            lessons = await db_manager.fetch_rag_lessons(symbol, limit=2)
            if lessons:
                memory_lines = []
                for idx, row in enumerate(lessons, 1):
                    action = row.get("action", "UNKNOWN")
                    pnl = row.get("pnl_percentage", 0.0)
                    lesson = row.get("lesson_extracted", "")
                    
                    pnl_str = f"{pnl:+.2f}%"
                    emoji = "🩸" if pnl < 0 else "💰"
                    if self.language == "zh":
                        memory_lines.append(f"{idx}. {emoji} 历史执行了 {action}，真实盈亏 [{pnl_str}]。提取教训：{lesson}")
                    else:
                        memory_lines.append(f"{idx}. {emoji} Historically executed {action}, actual PnL [{pnl_str}]. Lesson extracted: {lesson}")
                    
                if self.language == "zh":
                    memory_context = "【系统历史痛觉记忆 (RAG)】\n" + "\n".join(memory_lines)
                else:
                    memory_context = "[System Historical Pain Memory (RAG)]\n" + "\n".join(memory_lines)
        except Exception as e: 
            logger.debug(f"⚠️ RAG 记忆提取失败: {e}")
            
        return memory_context