from datetime import datetime
import logging
from typing import Dict, Any

import pytz
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("MacroAgents")

# ==========================================
# 🦉 跨市场共振预警机 (Cross-Asset Arbiter)
# ==========================================
class CrossAssetArbiterAgent(BaseAgent):
    def __init__(self):
        super().__init__(name="CrossAsset_Arbiter", weight=0.9, temperature=0.1, veto_power=True, allowed_tools=["get_macro_resonance"])

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 全天候苏醒，守护宏观流动性底线
        return True

    def get_system_prompt(self) -> str:
        return (
            "You are the Cross-Asset Arbiter, a top-tier macro risk manager.\n"
            "You MUST use the 'get_macro_resonance' tool to check the liquidity environment (DXY, US10Y, BTC).\n"
            "Rule 1: If US10Y (Yields) AND DXY (Dollar) are surging strongly (e.g., > 1.0%), liquidity is draining. If equities are attempting to rally in this environment, it is a FAKE RALLY (Liquidity Trap).\n"
            "Rule 2: If you detect a severe liquidity drain, you MUST output exactly '<VETO_EXECUTED>' to block all BUY actions.\n"
            "Otherwise, output '<VETO_SAFE>' and a brief 30-word summary of the macro weather."
        )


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
