# ==========================================
# 🧛‍♂️ 进阶特种兵：黑天鹅预言家
# ==========================================
from asyncio.log import logger
from typing import Any, Dict

from src.plugins.strategies.agents.base_agent import BaseAgent

class BlackSwanProphetAgent(BaseAgent):
    """
    职责: 绝对冷静的风控官。只关注极端波动率和连续暴跌。
    特权: 如果判定市场存在系统性崩盘风险，直接输出 <VETO_EXECUTED> 强制越过 CIO 终止买入。
    """
    def __init__(self):
        # 权重最高，温度最低(绝对理性)，拥有 VETO 一票否决权
        super().__init__(name="Black_Swan_Prophet", weight=1.0, temperature=0.0, veto_power=True)

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长拦截：只有在波动率极高或动量极度恶化时才将其唤醒
        volatility = features.get("Volatility_10_Pct", 0.0)
        momentum = features.get("Momentum_5_Pct", 0.0)
        logger.info(f"[BlackSwanProphetAgent]{symbol} Volatility: {volatility:.2f}, Momentum: {momentum:.2f}")
        return volatility > 3.0 or momentum < -4.0

    def get_system_prompt(self) -> str:
        # 🌟 修复 2：赋予大模型“数据异常（Artifact）”的鉴别能力！
        # 明确告诉它：跌 5% 可能是股灾，但几分钟跌 50% 绝对是数据 Bug！
        return (
            "You are the Black Swan Prophet. Your ONLY job is to detect market crashes.\n"
            "If Volatility is extreme (> 3.0) AND Momentum is severely negative (e.g., between -4.0% and -30.0%) indicating a true crash, you MUST output exactly '<VETO_EXECUTED>' to block BUY actions.\n"
            "CRITICAL EXCEPTION: If Momentum is astronomically negative or positive (e.g., < -40.0% or > +40.0%), it is a 'Data Artifact' or 'Stock Split' from the data feed, NOT a crash! You MUST ignore it.\n"
            "If the market is stable, undergoing normal correction, or shows Data Artifacts, you MUST output exactly '<VETO_SAFE>'.\n"
            "Keep your report under 40 words. Focus strictly on downside systemic risk."
        )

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