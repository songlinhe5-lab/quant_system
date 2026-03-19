import logging
from typing import Dict, Any

# 🌟 从进阶库中引入完美的智能体 DNA 基类
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("TechnicalAgents")

# ==========================================
# 🕵️‍♂️ 基础特种兵 1：趋势交易员 (The Trend Follower)
# ==========================================
class TrendFollowerAgent(BaseAgent):
    """
    职责: 核心进攻手。专注于移动平均线 (MA)、MACD 和整体趋势状态。
    特点: 顺势而为，在趋势确立时提供强劲的多头/空头火力。
    """
    def __init__(self):
        # 权重最高 (0.9)，温度低 (0.2, 理性客观)，无否决权
        super().__init__(name="Trend_Follower", weight=0.9, temperature=0.2, veto_power=False)

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长判定：作为常驻内阁成员，无论平时行情多无聊都必须保持清醒，全天候巡逻。
        return True

    def get_system_prompt(self) -> str:
        return (
            "You are a Trend Following Technical Analyst.\n"
            "Analyze the MA5, MA20, MACD, and Trend_Status.\n"
            "If MA5 is above MA20 and MACD is positive, lean strongly BULLISH.\n"
            "If MA5 is below MA20 and MACD is negative, lean strongly BEARISH.\n"
            "Provide a concise, objective reasoning under 40 words."
        )

# ==========================================
# 🧙‍♂️ 基础特种兵 2：均值回归师 (The Mean Reversion Risk)
# ==========================================
class MeanReversionAgent(BaseAgent):
    """
    职责: 核心防守手。专注于 RSI 等振荡指标。
    特点: 专门负责泼冷水，防止系统在最高点疯狂追高，或在最低点恐慌割肉。
    """
    def __init__(self):
        # 权重次高 (0.7)，温度极低 (0.1, 绝对保守严谨)，无否决权
        super().__init__(name="Mean_Reversion_Risk", weight=0.7, temperature=0.1, veto_power=False)

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长判定：防守雷达不能关机，永远保持清醒参与会议。
        return True

    def get_system_prompt(self) -> str:
        return (
            "You are a Mean Reversion Analyst focusing on overbought/oversold risks.\n"
            "Strict Rule: Check 'Macro_Regime' in features.\n"
            "If 'VOLATILE_CHOP': Lower your thresholds! Strongly signal BUY rebound if RSI_14 < 45, and SELL pullback if RSI_14 > 55.\n"
            "Otherwise: Signal SELL if RSI_14 > 75, and BUY if RSI_14 < 25.\n"
            "Provide a concise, risk-averse reasoning under 40 words."
        )

# ==========================================
# 🦅 基础特种兵 3：突破狙击手 (The Breakout Sniper)
# ==========================================
class BreakoutSniperAgent(BaseAgent):
    """
    职责: 动能捕获者。专门盯着异动量能。
    特点: 平时都在睡觉 (省 Token)，只有在发现主力资金进场引发巨量拉升时才出击。
    """
    def __init__(self):
        # 权重高 (0.8)，温度适中 (0.4, 需要一定的弹性来判断突破的有效性)，无否决权
        super().__init__(name="Breakout_Sniper", weight=0.8, temperature=0.4, veto_power=False)

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 🌟 幕僚长动态路由机制：
        # 只有当成交量激增比 (Volume_Surge_Ratio) 超过 2.0 倍时，才紧急呼叫它起床！
        # 震荡市绝对不消耗 API 费用。
        volume_surge = features.get("Volume_Surge_Ratio", 0.0)
        if volume_surge > 2.0:
            logger.info(f"🚨 [幕僚长] 侦测到 {symbol} 巨量异动 (Surge: {volume_surge}x)，紧急唤醒突破狙击手！")
            return True
        return False

    def get_system_prompt(self) -> str:
        return (
            "You are a Breakout Sniper. You have just been urgently woken up because of a massive Volume Surge.\n"
            "Analyze if this volume surge aligns with a positive Momentum_5_Pct and an UP_TREND.\n"
            "If yes, strongly advocate for a BUY to aggressively catch the breakout.\n"
            "Provide a highly energetic, aggressive, and concise reasoning under 40 words."
        )