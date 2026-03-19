from datetime import datetime
import logging
from typing import Dict, Any

import pytz

# 🌟 从进阶库中引入完美的智能体 DNA 基类
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("SentientAgents")

# ==========================================
# 📣 进阶特种兵：情绪嗅探犬
# ==========================================
class SentimentHoundAgent(BaseAgent):
    """
    职责: 发散思维，专门阅读和分析外部新闻事件，寻找利好/利空情绪，提供非结构化信息支持。
    """
    def __init__(self):
        # 权重较低，温度极高(极度感性，允许发散)，无否决权
        super().__init__(name="Sentiment_Hound", weight=0.5, temperature=0.8, veto_power=False)

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长拦截：只有当上下文中被注入了最新的突发新闻时才唤醒
        return "Latest_News" in features and bool(features["Latest_News"])

    def get_system_prompt(self) -> str:
        # 🌟 强化极性输出，加上尖括号便于 CIO 匹配
        return (
            "You are the Sentiment Hound. You analyze breaking news for market sentiment.\n"
            "Read the 'Latest_News' provided and explicitly state if the market emotion is <HIGHLY_BULLISH>, <HIGHLY_BEARISH>, or <NEUTRAL>.\n"
            "Explain your reasoning creatively and energetically in under 50 words."
        )

# ==========================================
# 🌊 市场叙事冲浪者 (Narrative Surfer)
# ==========================================
class NarrativeSurferAgent(BaseAgent):
    def __init__(self):
        super().__init__(name="Narrative_Surfer", weight=0.6, temperature=0.7, veto_power=False, allowed_tools=["get_sector_heatmap", "search_web_narrative"])

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 开盘前 30 分钟 (美东 09:00 - 09:30) 唤醒，定当日基调
        current_ts = features.get("current_ts")
        if not current_ts: return False
        
        ny_tz = pytz.timezone('America/New_York')
        ny_time = datetime.fromtimestamp(current_ts, ny_tz)
        hm = ny_time.hour * 100 + ny_time.minute
        
        if 900 <= hm <= 930:
            return True
        if features.get("Latest_News"):
            return True
        return False

    def get_system_prompt(self) -> str:
        return (
            "You are the Narrative Surfer. Your job is to catch the main theme of Wall Street today.\n"
            "Use the 'get_sector_heatmap' tool to see if money is flowing into Tech (Risk-On) or Utilities/Staples (Risk-Off).\n"
            "Use 'search_web_narrative' tool to query the target asset's current narrative or sector rotation.\n"
            "If the asset belongs to today's hot narrative (e.g., AI, Weight-loss drugs), lean BULLISH.\n"
            "If the narrative is fading, lean SELL. Keep it under 40 words."
        )