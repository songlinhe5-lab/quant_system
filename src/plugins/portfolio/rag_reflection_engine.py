import logging
import asyncio
import os
import aiohttp
from typing import Optional, Dict, Any

from src.core.component import BaseComponent
from src.plugins.domain_events import DecisionPnLUpdateEvent, AITokenUsageEvent

# 🌟 引入基类与刚刚封装的路由管家
from src.core.llm.llm_client import LLMClientRouter

logger = logging.getLogger("RAGReflectionEngine")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        "sys_prompt": (
            "你是一个极其严厉且顶尖的华尔街量化交易教练。\n"
            "你的任务是复盘 AI 交易员过去的决策，对比最终的真实盈亏 (PnL)，提取出能够被机器重新读取并学习的通用经验法则 (Lesson)。\n"
            "【规则】：\n"
            "1. 如果 PnL < 0 (亏损)：进行极度残酷的深度批判 (Critique)，指出它在技术面、宏观或情绪判断上犯了什么低级错误。提取的 Lesson 必须具有防守性和禁止性 (例如：严禁在 RSI > 75 时逆势做空)。\n"
            "2. 如果 PnL > 0 (盈利)：总结出成功的 Alpha 因子共振模式。提取的 Lesson 必须具有可复制性。\n"
            "3. 你的输出必须是纯 JSON 格式，包含 'critique' 和 'lesson' 两个字符串字段，且必须使用纯中文。\n"
            "【JSON 模板】:\n"
            "{\n"
            '  "critique": "指出推理中的逻辑谬误或成功的共振点",\n'
            '  "lesson": "高度浓缩的、具有强指令性的操作法则（将被注入未来的提示词中）"\n'
            "}"
        ),
        "user_prompt": (
            "交易标的: {symbol}\n"
            "当时执行的动作: {action} (置信度: {confidence}%)\n"
            "当时的推理逻辑: {reasoning}\n"
            "最终真实盈亏: {pnl_pct:+.2f}%\n\n"
            "请开始你的深度批判与法则提炼。"
        )
    },
    "en": {
        "sys_prompt": (
            "You are an extremely strict and top-tier Wall Street quantitative trading coach.\n"
            "Your task is to review the AI trader's past decisions, compare them with the final actual PnL, and extract universal rules (Lesson) that can be re-read and learned by the machine.\n"
            "[Rules]:\n"
            "1. If PnL < 0 (Loss): Conduct an extremely brutal deep critique, pointing out what rookie mistakes were made in technical, macro, or sentiment judgments. The extracted Lesson MUST be defensive and prohibitive (e.g., STRICTLY PROHIBITED to counter-trend short when RSI > 75).\n"
            "2. If PnL > 0 (Profit): Summarize the successful Alpha factor resonance pattern. The extracted Lesson MUST be replicable.\n"
            "3. Your output MUST be strictly in JSON format, containing two string fields: 'critique' and 'lesson'. The content must be in professional English.\n"
            "[JSON Template]:\n"
            "{\n"
            '  "critique": "Point out logical fallacies in reasoning or successful resonance points",\n'
            '  "lesson": "Highly condensed, strongly directive operational rules (to be injected into future prompts)"\n'
            "}"
        ),
        "user_prompt": (
            "Target Asset: {symbol}\n"
            "Executed Action: {action} (Confidence: {confidence}%)\n"
            "Original Reasoning: {reasoning}\n"
            "Final Actual PnL: {pnl_pct:+.2f}%\n\n"
            "Please begin your deep critique and rule extraction."
        )
    }
}

class RAGReflectionEngine(BaseComponent):
    """
    🧠 盘后冥想与反思引擎 (RAG Reflection Engine v2.6 - 路由管家剥离版)
    职责：
    1. 监听 SettlementEngine 发出的 DecisionPnLUpdateEvent (真实盈亏账单)。
    2. 根据 order_id 追溯提取 AI 当初的原始决策逻辑 (Original Reasoning) 与特征环境。
    3. 调用全局路由管家提取 LLM Provider，扮演“无情的交易教练”，对该笔交易进行深度批判。
    4. 将教训写回数据库，完成 RAG 灵魂进化的最终闭环。
    """
    plugin_id = "RAGReflectionEngine"

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("RAGReflectionEngine", {})
        
        # 🌐 国际化配置
        self.language = config.get("language", "zh")
        self.t = I18N_PROMPTS.get(self.language, I18N_PROMPTS["zh"])
        
        # 首选大模型提供商标识
        self.preferred_provider = config.get("llm_provider", "deepseek")
        
        # 🌟 实例化路由管家
        self.llm_router = LLMClientRouter(self.context)
        
        self.session: Optional[aiohttp.ClientSession] = None
        self._running = False

    async def startup(self) -> None:
        # 🌟 直接从路由管家中按需获取首选大模型
        client = self.llm_router.get_preferred_provider(self.preferred_provider)
        if not client or not client.api_key:
            logger.error("🚨 未配置有效的 API KEY 或大模型服务未挂载，冥想引擎将被锁定。")
            return
            
        self._running = True
        self.session = aiohttp.ClientSession()
        
        # 🌟 核心监听：只听真实盈亏落地的声音
        self.event_bus.subscribe(DecisionPnLUpdateEvent, self.on_pnl_updated)
        logger.info(f"🧠 灵魂觉醒：RAG 冥想与反思引擎已点火就绪！(执行引擎: {type(client).__name__} | 语言: {self.language.upper()})")

    async def shutdown(self) -> None:
        
        self.event_bus.unsubscribe(DecisionPnLUpdateEvent, self.on_pnl_updated)
        self._running = False
        if self.session and not self.session.closed:
            await self.session.close()
        logger.info("🧠 RAG 冥想引擎已安全休眠。")

    def _get_db_manager(self):
        """动态寻址数据库管家"""
        if hasattr(self.context, 'plugins'):
            for plugin in self.context.plugins.values():
                if hasattr(plugin, 'db_manager'):
                    return plugin.db_manager
        return None

    def _record_token_usage(self, source: str, model_name: str, prompt_tokens: int, completion_tokens: int):
        """上报 Token 消耗，接入全系统审计账单 (作为回调传递给 LLMProvider)"""
        if prompt_tokens > 0 or completion_tokens > 0:
            self.event_bus.publish(AITokenUsageEvent(
                timestamp=self.context.now_ts, source_plugin=source, model_name=model_name,
                prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, 
                total_tokens=prompt_tokens + completion_tokens
            ))

    async def _llm_facade_call(self, system_prompt: str, user_prompt: str) -> Optional[Dict[str, Any]]:
        """门面调用，委托给从路由管家提取的策略对象执行"""
        client = self.llm_router.get_preferred_provider(self.preferred_provider)
        if not client or not client.api_key:
            logger.error("🚨 大模型调用失败：路由管家未找到可用的大模型引擎。")
            return None
            
        # 将会话句柄和审计回调无缝透传给全局模型提供商
        if self.session is None:
            logger.error("🚨 大模型调用失败：HTTP 会话未初始化。")
            return None
        return await client.generate(self.session, system_prompt, user_prompt, self._record_token_usage)

    # ==========================================
    # 🧘‍♂️ 冥想与刻录业务主线
    # ==========================================
    async def on_pnl_updated(self, event: DecisionPnLUpdateEvent):
        if not self._running: return
        
        await asyncio.sleep(3.0)
        db = self._get_db_manager()
        if not db:
            logger.error("❌ 找不到 DatabaseManager，无法执行复盘。")
            return
            
        try:
            memory_row = await db.fetch_decision_by_order_id(event.executed_order_id)
            if not memory_row:
                logger.debug(f"⚠️ 未找到订单 {event.executed_order_id} 对应的 AI 记忆，跳过复盘。")
                return
                
            symbol = memory_row.get("symbol", "UNKNOWN")
            action = memory_row.get("action", "UNKNOWN")
            confidence = memory_row.get("confidence", 0.0)
            original_reasoning = memory_row.get("original_reasoning", "")
            pnl_pct = event.pnl_pct
            
            logger.info(f"🧘‍♂️ [进入冥想] 正在对 {symbol} ({action}) 的历史交易进行深度归因复盘... (盈亏: {pnl_pct:+.2f}%)")
            
            sys_prompt = self.t["sys_prompt"]
            user_prompt = self.t["user_prompt"].format(
                symbol=symbol, action=action, confidence=confidence, 
                reasoning=original_reasoning, pnl_pct=pnl_pct
            )
            
            reflection = await self._llm_facade_call(sys_prompt, user_prompt)
            if not reflection: return
            
            critique = reflection.get("critique", "")
            lesson = reflection.get("lesson", "")
            
            if not lesson: return
            
            pnl_color = "🔴" if pnl_pct < 0 else "🟢"
            log_msg = (
                f"\n{pnl_color} 战后反思分析 (RAG Memory) | 标的: {symbol} | 真实盈亏: {pnl_pct:+.2f}%\n"
                f"💡 提取教训 (Lesson): {lesson}\n"
                f"🔍 深度批判 (Critique): {critique}"
            )
            logger.warning(log_msg)
            
            combined_lesson = f"【深度批判】{critique} 【提炼法则】{lesson}" if self.language == "zh" else f"[Critique] {critique} [Lesson] {lesson}"
            await db.update_ai_memory_lesson(event.executed_order_id, combined_lesson)
            logger.info(f"💾 [RAG 闭环] 经验法则已成功刻录至 {symbol} 的物理海马体中！")
            
        except Exception as e:
            logger.error(f"💥 冥想反思引擎执行崩溃: {e}", exc_info=True)