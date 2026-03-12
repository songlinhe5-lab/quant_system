import logging
import json
import os
import time
import asyncio
from datetime import datetime, timezone
import aiohttp
from typing import List, Dict, Any, Optional

import numpy as np

# 💡 确保引入了新加入的 BreakoutSniperAgent
from src.plugins.strategies.agents.technical_agents import BreakoutSniperAgent, MeanReversionAgent, TrendFollowerAgent
from src.core.component import BaseComponent
from src.core.models import (
    HistoryDataRequestEvent, MarketHistoryEvent, PortfolioSnapshotEvent, StockEntity, SubscribeRequestEvent, 
    TickEvent, SignalEvent, ActionType, FillEvent, NewsEvent
)
from src.plugins.strategies.feature_engine import FeatureEngine

logger = logging.getLogger("AIAgentStrategy")

class AIAgentStrategy(BaseComponent):
    """
    赛博华尔街战略指挥部 (v0.6.4 - 增加全链路 Debug 与新闻感知)
    架构：Tick闪电驱动 + 异步多智能体集群 (The Swarm) + 幕僚长动态路由
    """
    
    def on_init(self) -> None:
        # ==========================================
        # 🌟 1. 配置寻址与初始化
        # ==========================================
        self.watch_list: List[str] = self.context.config.get("system", {}).get("watch_list", ["HK.00700", "HK.03690", "HK.00772"])
        strategy_config = self.context.config.get("plugin_configs", {}).get("AIAgentStrategy", {})
        
        self.model_name = strategy_config.get("model_name", "deepseek-chat")
        
        self.max_position_limit = strategy_config.get("max_position_limit", 100)
        self.signal_cooldown = strategy_config.get("signal_cooldown", 60.0)
        
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.api_url = "https://api.deepseek.com/chat/completions"
        self.session: Optional[aiohttp.ClientSession] = None
        
        # ==========================================
        # 🧠 2. 核心状态与特征引擎
        # ==========================================
        self.feature_engine = FeatureEngine(max_window=20)
        self.latest_features: Dict[str, dict] = {sym: {} for sym in self.watch_list}
        self.is_thinking: Dict[str, bool] = {sym: False for sym in self.watch_list}
        
        # 海马体缓存与熔断
        self.rag_cache: Dict[str, str] = {}
        self.rag_cache_time: Dict[str, float] = {}
        self.api_circuit_breaker_active = False
        
        # 持仓与冷却锁
        self.positions: Dict[str, int] = {sym: 0 for sym in self.watch_list}
        self.last_signal_time: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        
        # Tick 级思考冷却锁
        self.last_meeting_time: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        self.meeting_cooldown = max(strategy_config.get("poll_interval", 300), 60.0)
        
        self.is_running = False
        
        # Gemini Embedding 设定
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        embed_model = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
        self.clean_embed_model = embed_model.replace("models/", "")
        
        # ==========================================
        # 👔 3. 实例化内阁探员 (The Roster)
        # ==========================================
        self.agents = [
            TrendFollowerAgent(),
            MeanReversionAgent(),
            BreakoutSniperAgent()
        ]

    async def startup(self) -> None:
        if not self.api_key:
            logger.error("🚨 致命错误：未配置 DEEPSEEK_API_KEY，AI 大脑将被永久锁定。")
            return
            
        self.is_running = True
        self.session = aiohttp.ClientSession()
        
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history)
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_portfolio_snapshot)
        
        # 🌟 新增：订阅新闻事件，让新闻能够触发 AI 思考！
        self.event_bus.subscribe(NewsEvent, self.on_news_received)
        
        logger.info(f"🤖 AI 战略内阁已就绪 (Tick驱动模式) | 模型: {self.model_name} | 思考冷却: {self.meeting_cooldown}s | 部署探员: {len(self.agents)}名")
        
        await asyncio.sleep(1.0)
        
        for sym in self.watch_list:
            self.event_bus.publish(HistoryDataRequestEvent(
                timestamp=self.context.now_ts,
                source_plugin="AIAgentStrategy",
                symbol=sym, 
                timeframe="5M", 
                limit=100
            ))
            
        self.event_bus.publish(SubscribeRequestEvent(
            event_id=f"subscribe_req_{int(time.time())}", 
            symbols=self.watch_list
        ))

    async def shutdown(self) -> None:
        self.is_running = False
        if self.session and not self.session.closed:
            await self.session.close()
        logger.info("🤖 AI 战略内阁下线。")

    # ==========================================
    # ⚡ 神经元 1：感知与触发层 (事件直接点火)
    # ==========================================
    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        
        if symbol not in self.watch_list:
            logger.debug(f"🔇 [{symbol}] 忽略非监控标的 Tick 事件...")
            return
            
        latest = event.entity
        if latest.price <= 0:
            logger.warning(f"⚠️ [行情] {symbol} | 零价格 | 时间: {event.datetime_str}")
            return
            
        # 压入特征引擎
        features = self.feature_engine.push_and_extract(latest)
        if not features:
            # 🔍 DEBUG: 大量历史数据未就绪时，经常在这里被拦截
            logger.debug(f"🔇 [{symbol}] 特征计算未就绪 (K线数量不足20根)，无法唤醒大脑...")
            return
            
        # 更新特征缓存
        features["current_price"] = latest.price
        self.latest_features[symbol] = features
        
        # 判断是否正在思考
        if self.is_thinking.get(symbol, False):
            logger.debug(f"🔇 [{symbol}] CIO 正在开会中，忽略当前 Tick 触发...")
            return 
            
        now = time.time()
        last_time = self.last_meeting_time.get(symbol, 0.0)
        
        # 物理防波堤：检查冷却期
        if now - last_time < self.meeting_cooldown:
            logger.debug(f"🔇 [{symbol}] 处于 {self.meeting_cooldown}s 思考冷却期内，静默...")
            return
            
        # 判断市场是否开盘
        if not self._is_market_open(symbol):
            logger.debug(f"🔇 [{symbol}] 市场未开盘 (不在核心交易时段)，阻止点火...")
            return
            
        # 立即上锁，防止高频 Tick 并发打穿 API
        self.last_meeting_time[symbol] = now
        self.is_thinking[symbol] = True
        
        logger.info(f"🧠 [{symbol}] 行情跃动！条件满足，唤醒 DeepSeek 探员...")
        asyncio.create_task(self._think_and_act(symbol, features.copy()))

    async def on_news_received(self, event: NewsEvent) -> None:
        """🌟 新增：由新闻事件直接触发的突发性会议"""
        symbol = event.symbol
        if symbol not in self.watch_list:
            return
            
        logger.info(f"🔔 [新闻刺激] 接收到 {symbol} 的突发新闻: {event.title}")
        
        features = self.latest_features.get(symbol, {})
        if not features:
            logger.warning(f"⚠️ [{symbol}] 新闻触发时，底层特征引擎尚无数据缓存！")
            return
            
        if self.is_thinking.get(symbol, False):
            logger.warning(f"⚠️ [{symbol}] 新闻到达，但 CIO 正在处理其他会议，忽略本次刺激。")
            return
            
        # 新闻刺激属于高优事件，直接绕过 meeting_cooldown (但仍需记录最新时间防止并发)
        self.last_meeting_time[symbol] = time.time()
        self.is_thinking[symbol] = True
        
        # 把新闻内容塞入特征字典，让 Agent 看到
        features_copy = features.copy()
        features_copy["Latest_News"] = f"Title: {event.title} | Content: {event.content}"
        
        logger.info(f"🚨 [{symbol}] 启动紧急新闻分析局...")
        asyncio.create_task(self._think_and_act(symbol, features_copy))

    async def on_market_history(self, event: MarketHistoryEvent):
        if event.symbol not in self.watch_list:
            return
            
        if hasattr(self.feature_engine, "bulk_load"):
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
                logger.info(f"🔋 [记忆重载] {event.symbol} 的历史切片已熔铸至海马体！特征已就绪。")
            else:
                logger.warning(f"⚠️ [记忆重载] {event.symbol} 获取的历史数据不足 20 根，特征无法生成！")

    async def on_fill(self, event: FillEvent) -> None:
        symbol = event.symbol
        if symbol in self.positions:
            if event.action == ActionType.BUY:
                self.positions[symbol] += event.filled_quantity
                logger.info(f"💼 [大脑内账] {symbol} 买入成交 {event.filled_quantity}，当前持有: {self.positions[symbol]}")
            elif event.action == ActionType.SELL:
                self.positions[symbol] -= event.filled_quantity
                logger.info(f"💼 [大脑内账] {symbol} 卖出成交 {event.filled_quantity}，当前持有: {self.positions[symbol]}")

    async def on_portfolio_snapshot(self, event: PortfolioSnapshotEvent) -> None:
        if not hasattr(event, 'positions'):
            return
            
        for sym in self.watch_list:
            real_pos = event.positions.get(sym, 0)
            if self.positions.get(sym) != real_pos:
                logger.debug(f"🔄 [记忆同步] 纠正 {sym} 认知仓位: {self.positions.get(sym)} -> 真实仓位: {real_pos}")
                self.positions[sym] = real_pos
                
    # ==========================================
    # 🧠 神经元 2：思考执行层 (异步脱离)
    # ==========================================
    async def _think_and_act(self, symbol: str, features: Dict[str, Any]):
        try:
            decision = await self._conduct_swarm_meeting(symbol, features)
            await self._process_decision(symbol, decision, features)
        except Exception as e:
            logger.error(f"❌ 内阁会议崩溃 ({symbol}): {e}", exc_info=True)
        finally:
            self.is_thinking[symbol] = False 

    # ==========================================
    # 🗣️ 神经元 3：多智能体并发调度 (幕僚长机制)
    # ==========================================
    async def _conduct_swarm_meeting(self, symbol: str, features: dict) -> dict:
        active_agents = [a for a in self.agents if a.should_wake_up(symbol, features)]
        agent_names = [a.name for a in active_agents]
        logger.info(f"👔 [幕僚长调度] {symbol} 触发唤醒序列，参会专家: {agent_names}")
        
        # 🔍 DEBUG: 如果没有专家醒来，直接中断
        if not active_agents:
            logger.warning(f"⚠️ [{symbol}] 没有专家接单，会议强制流会。")
            return {"action": "HOLD", "reason": "No agents activated", "confidence": 0}

        tasks = [
            agent.analyze(symbol, features, self.api_url, self.api_key, self.model_name, self.session) 
            for agent in active_agents
        ]
        tasks.append(self._retrieve_past_lessons(symbol, json.dumps(features)))
        
        meeting_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        memory_report = meeting_results[-1]
        if isinstance(memory_report, Exception) or memory_report is None:
            memory_report = ""
        elif not isinstance(memory_report, str):
            memory_report = str(memory_report)
                
        analyst_results = meeting_results[:-1]
        reports_summary = []
        for result in analyst_results:
            if isinstance(result, Exception):
                logger.error(f"专家分析异常: {result}")
                continue
            reports_summary.append(result)
        
        return await self._ask_cio_judge(symbol, reports_summary, memory_report)

    async def _ask_cio_judge(self, symbol: str, reports: list, memory: str) -> dict:
        debate_context = ""
        for agent_name, report in reports:
            debate_context += f"--- [{agent_name}] Report ---\n{report}\n\n"

        system_prompt = (
            "You are the Chief Investment Officer (CIO) of an elite quant fund. "
            "You will receive reports from your specialized analysts. "
            "Your job is to weigh their arguments, consider the System Memory, and make the FINAL decision.\n"
            "Rules:\n"
            "1. If Trend_Follower is bullish but Mean_Reversion_Risk warns of extreme RSI (>75), heavily lean towards HOLD or SELL.\n"
            "2. If Breakout_Sniper reports a massive volume surge matching the trend, assign high confidence to BUY.\n"
            "3. If System Memory warns of a previous loss in a similar pattern, strictly override to HOLD.\n"
            "You MUST output strictly in JSON format: {\"action\": \"BUY\"|\"SELL\"|\"HOLD\", \"reason\": \"<brief synthesis of the debate>\", \"confidence\": <0-100>}"
        )
        
        user_prompt = f"Asset: {symbol}\n{debate_context}\n[System Memory Feedback]: {memory if memory else 'None'}"
        
        response_text = await self._pure_llm_call(system_prompt, user_prompt, require_json=True)
        try:
            return json.loads(response_text)
        except json.JSONDecodeError:
            logger.error(f"❌ CIO 返回非标准 JSON: {response_text}")
            return {"action": "HOLD", "reason": "CIO JSON Error", "confidence": 0}

    # ==========================================
    # 🔌 底层通信管道：绝对纯净的 API 请求器
    # ==========================================
    async def _pure_llm_call(self, system_prompt: str, user_prompt: str, require_json: bool = False) -> str:
        if not self.session: 
            return '{"action": "HOLD"}'

        headers = {
            "Authorization": f"Bearer {self.api_key}", 
            "Content-Type": "application/json"
        }
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.1,
            "response_format": {"type": "json_object"}
        }
        if require_json:
            payload["response_format"] = {"type": "json_object"}

        try:
            async with self.session.post(self.api_url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status != 200:
                    err = await resp.text()
                    return f'{{"action": "HOLD", "reason": "API Error: {resp.status} - {err}"}}'
                data = await resp.json()
                return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            return f'{{"action": "HOLD", "reason": "Network Error: {str(e)}"}}'

    # ==========================================
    # 🎯 神经元 4：决策解析与信号发射 (含状态校验)
    # ==========================================
    async def _process_decision(self, symbol: str, decision: Dict[str, Any], features: Dict[str, Any]):
        action_str = str(decision.get("action", "HOLD")).upper()
        reason = str(decision.get("reason", "No reason provided"))
        
        try:
            confidence = float(decision.get("confidence", 0.0))
        except ValueError:
            confidence = 0.0
            
        decision_color = "🟢" if action_str == "BUY" else "🔴" if action_str == "SELL" else "⚪"
        
        curr_price = features.get("current_price", 0.0)
        rsi = features.get("RSI_14", 0.0)
        macd_hist = features.get("MACD_Histogram", 0.0)
        trend = features.get("Trend_Status", "UNKNOWN")
        vol_surge = features.get("Volume_Surge_Ratio", 0.0)
        
        feature_proof = f"现价:${curr_price} | RSI:{rsi} | MACD柱:{macd_hist} | 趋势:{trend} | 量能激增:{vol_surge}x"
        
        logger.info(
            f"🧠 [ 意识流转译 | 标的: {symbol} ]\n"
            f"   ├─ 实盘特征溯源: {feature_proof}\n"
            f"   ├─ 潜意识置信度: {confidence}%\n"
            f"   ├─ 逻辑推理回放: 「{reason}」\n"
            f"   └─ 最终神经指令: {decision_color} 执行 {action_str} 协议"
        )
        
        if action_str in ["BUY", "SELL"] and confidence >= 70.0:
            current_price = features.get("current_price", 0.0) 
            if current_price <= 0: 
                return
            
            current_price = round(float(current_price), 3)
            
            lot_sizes_cache = getattr(self.context, 'lot_sizes', {})
            symbol_lot_size = lot_sizes_cache.get(symbol, 100)
            
            target_quantity = getattr(self, 'max_position_limit', 100) 
            aligned_quantity = max(1, round(target_quantity / symbol_lot_size)) * symbol_lot_size
                
            now = time.time()
            last_time = self.last_signal_time.get(symbol, 0.0)
            if now - last_time < self.signal_cooldown:
                logger.debug(f"⏳ {symbol} 处于策略发射冷却期，主动截断冗余 {action_str} 信号。")
                return
                
            current_pos = self.positions.get(symbol, 0)
            if action_str == "BUY" and current_pos >= self.max_position_limit:
                logger.info(f"🛑 {symbol} 已达到目标上限仓位 ({current_pos})，休眠 BUY 指令。")
                return
            if action_str == "SELL" and current_pos <= 0:
                logger.info(f"🛑 {symbol} 底仓不足 ({current_pos})，休眠 SELL 指令。")
                return

            self.last_signal_time[symbol] = now
            
            sig = SignalEvent(
                timestamp=self.context.now_ts,
                source_plugin="AIAgentStrategy",
                symbol=symbol,
                action=ActionType.BUY if action_str == "BUY" else ActionType.SELL,
                suggested_quantity=aligned_quantity,
                confidence_score=confidence,
                rationale=json.dumps({"reason": reason, "features": features}, ensure_ascii=False),
                price=current_price
            )
            self.event_bus.publish(sig)
            logger.warning(f"⚡ [AI 执行协议] {symbol} {action_str} 信号已出膛，送往风控管线！")

    def _is_market_open(self, symbol: str) -> bool:
        now_utc = datetime.now(timezone.utc)
        if now_utc.weekday() >= 5: 
            return False
        
        current_utc_hm = now_utc.hour * 100 + now_utc.minute
        if symbol.startswith("US."):
            return 1300 <= current_utc_hm <= 2100
        elif symbol.startswith("HK."):
            return (130 <= current_utc_hm <= 400) or (500 <= current_utc_hm <= 800)
        return True
    
    async def _get_embedding_rest(self, text: str) -> Optional[np.ndarray]:
        if not self.gemini_api_key: return None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.clean_embed_model}:embedContent?key={self.gemini_api_key}"
        payload = {
            "model": f"models/{self.clean_embed_model}",
            "content": {"parts": [{"text": text}]}
        }
        async with aiohttp.ClientSession() as session:
            try:
                timeout = aiohttp.ClientTimeout(total=5)
                async with session.post(url, json=payload, timeout=timeout) as resp:
                    data = await resp.json()
                    if 'embedding' in data and 'values' in data['embedding']:
                        vector = data['embedding']['values']
                        return np.array(vector, dtype=np.float32)
                    elif 'error' in data:
                        err_code = data['error'].get('code')
                        err_status = data['error'].get('status')
                        if err_code == 429 or err_status == 'RESOURCE_EXHAUSTED':
                            logger.warning("🚨 [全局熔断] RAG 向量 API 额度耗尽！自动切断海马体。")
                            self.api_circuit_breaker_active = True
                        else:
                            logger.warning(f"⚠️ Gemini 异常: {data}")
                    return None
            except Exception as e:
                logger.warning(f"⚠️ 向量化网络请求失败: {e}")
                return None

    async def _retrieve_past_lessons(self, symbol: str, current_context_str: str) -> str:
        if self.api_circuit_breaker_active or not getattr(self.context, 'db', None) or not self.gemini_api_key:
            return ""
        
        now = time.time()
        if symbol in self.rag_cache and (now - self.rag_cache_time.get(symbol, 0)) < 300:
            return self.rag_cache[symbol]

        try:
            current_vector = await self._get_embedding_rest(current_context_str)
            if current_vector is None: return ""

            query = "SELECT lesson_extracted, lesson_embedding, pnl_percentage FROM ai_decision_memory WHERE lesson_embedding IS NOT NULL"
            rows = await self.context.db.fetch_all(query)
            if not rows: return ""

            best_similarity, best_lesson, best_pnl = -1.0, "", 0.0

            for lesson, blob, pnl in rows:
                if not blob or lesson == "No lesson": continue
                past_vector = np.frombuffer(blob, dtype=np.float32)
                if current_vector.shape != past_vector.shape: continue
                
                norm_curr = np.linalg.norm(current_vector)
                norm_past = np.linalg.norm(past_vector)
                if norm_curr == 0 or norm_past == 0: continue
                    
                similarity = np.dot(current_vector, past_vector) / (norm_curr * norm_past)
                if similarity > best_similarity and similarity > 0.82:
                    best_similarity, best_lesson, best_pnl = similarity, lesson, pnl

            if best_lesson:
                outcome = "PROFITABLE" if best_pnl > 0 else "LOSS-MAKING"
                logger.info(f"🧠 [海马体唤醒] 发现相似度 {best_similarity:.2f} 的情境！战绩: {outcome} ({best_pnl:+.2f}%)")
                
                rag_prompt = f"""
                [SYSTEM MEMORY ALERT - PRIORITY HIGHEST]
                You faced a highly similar market condition in the past. 
                Financial outcome then: {outcome} ({best_pnl:+.2f}%).
                Your self-reflection rule: "{best_lesson}"
                You MUST evaluate the current market using this lesson.
                """
                self.rag_cache[symbol] = rag_prompt
                self.rag_cache_time[symbol] = now
                return rag_prompt
        except Exception as e:
            logger.error(f"⚠️ RAG 记忆检索系统异常: {e}")
        return ""