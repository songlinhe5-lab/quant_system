import logging
import math
from typing import Dict, Any, List, Tuple

logger = logging.getLogger("MemoryManager")

class MemoryContextManager:
    """
    🗄️ 潜意识与记忆管家 (Memory Context Manager)
    职责:
    1. 提取并清理 RAG 数据库中的历史交易教训。
    2. 计算突发新闻 NLP 情绪的半衰期物理衰减。
    """
    def __init__(self, context: Any, language: str = "zh"):
        self.context = context
        self.language = language

    async def get_rag_memory(self, symbol: str) -> str:
        """🧠 痛觉记忆提取器 (RAG Memory Builder)"""
        memory_context = "无相关历史交易损失警告。" if self.language == "zh" else "No relevant historical trading loss warnings."
        
        db_manager = None
        if hasattr(self.context, 'plugins'):
            for plugin in self.context.plugins.values():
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

    def calculate_decayed_sentiment(self, symbol: str, current_ts: float, news_sentiment_memory: Dict[str, List[Dict[str, Any]]]) -> Tuple[float, List[Dict[str, Any]]]:
        """【降维对齐】NLP 情感的物理衰减积分 (Decay Factor)"""
        half_life = 3600 * 2  # 新闻半衰期为 2 小时 (7200秒)
        decay_rate = math.log(2) / half_life
        total_sentiment = 0.0
        valid_memory = []
        
        for news_item in news_sentiment_memory.get(symbol, []):
            age_seconds = current_ts - news_item["ts"]
            if age_seconds < 3600 * 24 * 3: # 丢弃超过 3 天的老新闻
                weight = math.exp(-decay_rate * max(0, age_seconds))
                total_sentiment += news_item["score"] * weight
                valid_memory.append(news_item)
                
        return round(total_sentiment, 3), valid_memory