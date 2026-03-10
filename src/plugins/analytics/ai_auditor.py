from datetime import datetime, timedelta
import json
import logging
import asyncio
import aiohttp
import numpy as np
from typing import Dict, Any
from src.core.component import BaseComponent

logger = logging.getLogger("AIAuditor")

class AIAuditor(BaseComponent):
    """
    AI 盘后反思与审计引擎 (The Hippocampus - Pure REST)
    职责：结算 AI 决策的盈亏，直连 Gemini REST API 生成自我批判并向量化。
    """
    def on_init(self) -> None:
        self.db = self.context.db
        cfg = self.context.config.get("plugin_configs", {}).get("AIAuditor", {})
        
        self.api_key = cfg.get("api_key", "")
        self.model_name = cfg.get("model", "gemini-2.5-flash") 
        self.embedding_model = cfg.get("embedding_model", "text-embedding-004")
        
        # 定时反思配置 (默认每天 16:15 港股收盘后执行)
        self.reflection_time = cfg.get("reflection_time", "16:15") 
        
        # 剥离 "models/" 前缀（如果有），方便 URL 拼接
        self.clean_embed_model = self.embedding_model.replace("models/", "")
        self._running = False

    async def startup(self):
        if not self.api_key:
            logger.warning("⚠️ AIAuditor 缺少 Gemini API Key，反思引擎处于休眠状态。")
            return
        
        self._running = True
        logger.info(f"🧠 AI 反思大脑已挂载 (纯 REST 模式) | 推理: {self.model_name} | 向量: {self.clean_embed_model}")
        
        # logger.info(f"⏰ 已设定每日定时反思时刻: {self.reflection_time}")
        
        # # 启动后台生物钟协程
        # asyncio.create_task(self._cron_reflection_loop())

    async def shutdown(self):
        self._running = False
        if not self.db or not self.api_key:
            return
            
        logger.info("🧘‍♂️ 系统进入冥想状态，AI 正在进行盘后自我反思...")
        await self._conduct_post_market_reflection()


    async def _cron_reflection_loop(self):
        """后台生物钟：精确踩点触发盘后反思"""
        # 解析目标小时和分钟
        target_hour, target_minute = map(int, self.reflection_time.split(':'))
        
        while self._running:
            try:
                # 获取系统当前时间 (支持回测时钟或真实时钟)
                now_ts = self.context.now_ts
                now_val = self.context.now_ts
                if isinstance(now_val, (int, float)):
                    now = datetime.fromtimestamp(now_val)
                else:
                    # 假设它本来就是 datetime 对象
                    now = now_val
                
                # 计算下一次触发时间
                target_time = now.replace(hour=target_hour, minute=target_minute, second=0, microsecond=0)
                
                # 如果今天的时间已经过了，就定在明天
                if now >= target_time:
                    target_time += timedelta(days=1)
                
                # 计算需要休眠的秒数
                sleep_seconds = (target_time - now).total_seconds()
                
                logger.debug(f"⏱️ 距离下一次 AI 盘后反思还有 {sleep_seconds:.0f} 秒 ({target_time.strftime('%Y-%m-%d %H:%M:%S')})")
                
                # 聪明休眠法：不要一次性 sleep 好几个小时，万一系统 _running 状态改变会无法退出
                # 我们切分成小块休眠，每 60 秒醒来检查一次状态
                while sleep_seconds > 0 and self._running:
                    await asyncio.sleep(min(sleep_seconds, 60))
                    sleep_seconds -= 60
                
                # 时间到了，且系统还在运行，开始执行反思！
                if self._running:
                    logger.info("🔔 叮！盘后反思时间到，系统进入每日冥想状态...")
                    await self._conduct_post_market_reflection()
                    
                    # 为了防止在同一分钟内被多次触发，强制再休眠 61 秒跨过这个时刻
                    await asyncio.sleep(61)
                    
            except Exception as e:
                logger.error(f"❌ 定时反思巡检器异常: {e}")
                await asyncio.sleep(60)
                
    async def _conduct_post_market_reflection(self):
        """执行盘后复盘核心逻辑"""
        try:
            query = """
                SELECT id, symbol, action, market_context, original_reasoning, created_at 
                FROM ai_decision_memory 
                WHERE post_reflection IS NULL
            """
            unreflected_decisions = await self.db.fetch_all(query)
            
            if not unreflected_decisions:
                logger.info("✨ 所有决策均已完成复盘，记忆库是最新的。")
                return

            logger.info(f"🔍 发现 {len(unreflected_decisions)} 笔未复盘决策，开始提取教训...")

            # 创建一个共用的 HTTP 异步会话池
            async with aiohttp.ClientSession() as session:
                for decision in unreflected_decisions:
                    db_id, symbol, action, context_str, reasoning, created_at = decision
                    
                    # 1. 计算 PnL
                    context_dict = json.loads(context_str)
                    execution_price = float(context_dict.get("current_price", 0.0))
                    
                    current_prices = getattr(self.context, 'current_prices', {})
                    latest_price = current_prices.get(symbol, execution_price)
                    
                    pnl_pct = 0.0
                    if execution_price > 0:
                        if action == "BUY":
                            pnl_pct = ((latest_price - execution_price) / execution_price) * 100
                        elif action == "SELL":
                            pnl_pct = ((execution_price - latest_price) / execution_price) * 100

                    # 2. 调用 REST API 进行文字反思
                    reflection, lesson = await self._generate_reflection(session, action, symbol, reasoning, context_str, pnl_pct)
                    
                    # 3. 调用 REST API 生成高维向量
                    vector_blob = await self._generate_embedding(session, lesson)
                    
                    # 4. 更新数据库
                    update_sql = """
                        UPDATE ai_decision_memory 
                        SET pnl_percentage = ?, post_reflection = ?, lesson_extracted = ?, lesson_embedding = ?
                        WHERE id = ?
                    """
                    await self.db.execute(update_sql, (pnl_pct, reflection, lesson, vector_blob, db_id))
                    await self.db.commit()
                    
                    color = "🟢 盈利" if pnl_pct > 0 else ("🔴 亏损" if pnl_pct < 0 else "⚪ 打平")
                    logger.debug(f"💡 [潜意识沉淀] {symbol} {action} | {color} {pnl_pct:+.2f}% | 教训: {lesson}")

            logger.info("💾 盘后复盘完成，所有经验向量已刻录至数据库。")
            
        except Exception as e:
            logger.error(f"❌ 盘后反思引擎异常: {e}", exc_info=True)

    async def _generate_reflection(self, session: aiohttp.ClientSession, action: str, symbol: str, reasoning: str, context: str, pnl_pct: float):
        """原生 REST 呼叫 Gemini 获取 JSON 反思"""
        outcome = "PROFITABLE" if pnl_pct > 0 else ("LOSS-MAKING" if pnl_pct < 0 else "NEUTRAL")
        prompt = f"""
        You are a highly critical Quantitative Trading Evaluator. Review this decision:
        - Asset: {symbol}
        - Action: {action}
        - PnL: {pnl_pct:+.2f}% ({outcome})
        - Context: {context}
        - Reasoning: "{reasoning}"
        
        Task:
        1. Critically analyze why it succeeded/failed.
        2. Extract a concise, universal trading rule/lesson (max 20 words).
        Output MUST be valid JSON: {{"critique": "...", "lesson": "..."}}
        """
        
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"}
        }
        
        try:
            async with session.post(
                url,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=20)
            ) as resp:
                data = await resp.json()
                text_res = data['candidates'][0]['content']['parts'][0]['text']
                result = json.loads(text_res)
                return result.get("critique", "No reflection"), result.get("lesson", "No lesson")
        except Exception as e:
            logger.warning(f"⚠️ Gemini REST 反思失败: {e}")
            return "Reflection failed", "No lesson extracted"

    async def _generate_embedding(self, session: aiohttp.ClientSession, text: str) -> bytes:
        """原生 REST 呼叫 Gemini 转化为向量"""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.clean_embed_model}:embedContent?key={self.api_key}"
        payload = {
            "model": f"models/{self.clean_embed_model}",
            "content": {"parts": [{"text": text}]}
        }
        
        try:
            async with session.post(
                url,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                data = await resp.json()
                vector = data['embedding']['values']
                # 转化为 SQLite 可存的 numpy BLOB (768 维)
                return np.array(vector, dtype=np.float32).tobytes()
        except Exception as e:
            logger.warning(f"⚠️ Gemini REST 向量生成失败: {e}")
            return np.zeros(768, dtype=np.float32).tobytes()