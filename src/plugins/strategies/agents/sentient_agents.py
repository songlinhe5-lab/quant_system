from datetime import datetime
import logging
from typing import Dict, Any

import pytz

# 🌟 从进阶库中引入完美的智能体 DNA 基类
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("SentientAgents")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # SentimentHoundAgent 提示词
        "sh_sys_prompt": (
            "你是情绪嗅探犬 (Sentiment Hound)。你的职责是发散思维，专门分析突发新闻中的市场情绪。\n"
            "阅读提供的 'Latest_News'，并明确指出市场情绪是 <HIGHLY_BULLISH> (极度看涨), <HIGHLY_BEARISH> (极度看跌), 还是 <NEUTRAL> (中性)。\n"
            "用充满活力和创意的语言在 50 字以内解释你的推理逻辑。"
        ),
        
        # NarrativeSurferAgent 提示词
        "ns_sys_prompt": (
            "你是市场叙事冲浪者 (Narrative Surfer)。你的工作是捕捉今天华尔街的主线叙事。\n"
            "使用 'get_sector_heatmap' 工具查看资金是流入科技股 (Risk-On/进攻) 还是公用事业/消费品 (Risk-Off/防御)。\n"
            "使用 'search_web_narrative' 工具查询目标资产当前的市场叙事或板块轮动情况。\n"
            "如果该资产属于当下的热门叙事 (例如 AI, 减肥药)，请倾向于 BUY (看涨)。\n"
            "如果叙事正在消退，请倾向于 SELL (看跌)。字数控制在 40 字以内。"
        )
    },
    "en": {
        # SentimentHoundAgent 提示词
        "sh_sys_prompt": (
            "You are the Sentiment Hound. You analyze breaking news for market sentiment.\n"
            "Read the 'Latest_News' provided and explicitly state if the market emotion is <HIGHLY_BULLISH>, <HIGHLY_BEARISH>, or <NEUTRAL>.\n"
            "Explain your reasoning creatively and energetically in under 50 words."
        ),
        
        # NarrativeSurferAgent 提示词
        "ns_sys_prompt": (
            "You are the Narrative Surfer. Your job is to catch the main theme of Wall Street today.\n"
            "Use the 'get_sector_heatmap' tool to see if money is flowing into Tech (Risk-On) or Utilities/Staples (Risk-Off).\n"
            "Use 'search_web_narrative' tool to query the target asset's current narrative or sector rotation.\n"
            "If the asset belongs to today's hot narrative (e.g., AI, Weight-loss drugs), lean BULLISH.\n"
            "If the narrative is fading, lean SELL. Keep it under 40 words."
        )
    }
}

# ==========================================
# 📣 进阶特种兵：情绪嗅探犬
# ==========================================
class SentimentHoundAgent(BaseAgent):
    """
    职责: 发散思维，专门阅读和分析外部新闻事件，寻找利好/利空情绪，提供非结构化信息支持。
    """
    def __init__(self, language: str = "zh"):
        # 权重较低，温度极高(极度感性，允许发散)，无否决权
        super().__init__(name="Sentiment_Hound", weight=0.5, temperature=0.8, veto_power=False)
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长拦截：只有当上下文中被注入了最新的突发新闻时才唤醒
        return "Latest_News" in features and bool(features["Latest_News"])

    def get_system_prompt(self) -> str:
        # 🌟 强化极性输出，加上尖括号便于 CIO 匹配
        return self.t["sh_sys_prompt"]

# ==========================================
# 🌊 市场叙事冲浪者 (Narrative Surfer)
# ==========================================
class NarrativeSurferAgent(BaseAgent):
    def __init__(self, language: str = "zh"):
        super().__init__(
            name="Narrative_Surfer", 
            weight=0.6, 
            temperature=0.7, 
            veto_power=False, 
            allowed_tools=["get_sector_heatmap", "search_web_narrative"]
        )
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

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
        return self.t["ns_sys_prompt"]