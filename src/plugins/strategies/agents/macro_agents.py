from datetime import datetime
import logging
from typing import Dict, Any

import pytz
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("MacroAgents")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # CrossAssetArbiterAgent 提示词
        "ca_sys_prompt": (
            "你是跨市场共振预警机 (Cross-Asset Arbiter)，顶级的宏观风控专家。\n"
            "你必须使用 'get_macro_resonance' 工具来检查流动性环境 (美元指数 DXY, 美债收益率 US10Y, 比特币 BTC)。\n"
            "【规则 1】：如果 US10Y (美债收益率) AND DXY (美元指数) 同时强劲飙升 (例如涨幅 > 1.0%)，说明流动性正在急剧枯竭。在这种环境下，如果股市试图上涨，那就是虚假反弹 (流动性陷阱/接飞刀)。\n"
            "【规则 2】：如果你检测到严重的流动性枯竭，你必须精确输出 '<VETO_EXECUTED>' 行使一票否决权，强行阻断所有的 BUY (买入) 行动。\n"
            "在其他安全或正常回调的环境下，请输出 '<VETO_SAFE>'，并附带一段 30 字以内的宏观天气简评。"
        ),
        
        # BlackSwanProphetAgent 提示词
        "bs_sys_prompt": (
            "你是黑天鹅先知 (Black Swan Prophet)。你唯一的工作就是探测市场崩盘。\n"
            "如果波动率极高 (> 3.0) 且 动量严重为负 (例如在 -4.0% 到 -30.0% 之间) 暗示真正的系统性崩盘，你必须精确输出 '<VETO_EXECUTED>' 行使一票否决权，强行阻断 BUY (买入) 行动。\n"
            "【致命例外】：如果动量出现天文数字般的暴跌或暴涨 (例如 < -40.0% 或 > +40.0%)，这通常是数据源的 '数据异常 (Data Artifact)' 或是 '股票拆合股 (Stock Split)'，绝对不是崩盘！你必须忽略它。\n"
            "如果市场稳定、处于正常回调期，或只是出现数据异常，你必须精确输出 '<VETO_SAFE>'。\n"
            "请将你的报告控制在 40 字以内。严格专注于防范下行系统性风险。"
        )
    },
    "en": {
        # CrossAssetArbiterAgent 提示词
        "ca_sys_prompt": (
            "You are the Cross-Asset Arbiter, a top-tier macro risk manager.\n"
            "You MUST use the 'get_macro_resonance' tool to check the liquidity environment (DXY, US10Y, BTC).\n"
            "Rule 1: If US10Y (Yields) AND DXY (Dollar) are surging strongly (e.g., > 1.0%), liquidity is draining. If equities are attempting to rally in this environment, it is a FAKE RALLY (Liquidity Trap).\n"
            "Rule 2: If you detect a severe liquidity drain, you MUST output exactly '<VETO_EXECUTED>' to block all BUY actions.\n"
            "Otherwise, output '<VETO_SAFE>' and a brief 30-word summary of the macro weather."
        ),
        
        # BlackSwanProphetAgent 提示词
        "bs_sys_prompt": (
            "You are the Black Swan Prophet. Your ONLY job is to detect market crashes.\n"
            "If Volatility is extreme (> 3.0) AND Momentum is severely negative (e.g., between -4.0% and -30.0%) indicating a true crash, you MUST output exactly '<VETO_EXECUTED>' to block BUY actions.\n"
            "CRITICAL EXCEPTION: If Momentum is astronomically negative or positive (e.g., < -40.0% or > +40.0%), it is a 'Data Artifact' or 'Stock Split' from the data feed, NOT a crash! You MUST ignore it.\n"
            "If the market is stable, undergoing normal correction, or shows Data Artifacts, you MUST output exactly '<VETO_SAFE>'.\n"
            "Keep your report under 40 words. Focus strictly on downside systemic risk."
        )
    }
}

# ==========================================
# 🦉 跨市场共振预警机 (Cross-Asset Arbiter)
# ==========================================
class CrossAssetArbiterAgent(BaseAgent):
    def __init__(self, language: str = "zh"):
        super().__init__(
            name="CrossAsset_Arbiter", 
            weight=0.9, 
            temperature=0.1, 
            veto_power=True, 
            allowed_tools=["get_macro_resonance"]
        )
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 全天候苏醒，守护宏观流动性底线
        return True

    def get_system_prompt(self) -> str:
        # 🌟 返回对应语言的 System Prompt
        return self.t["ca_sys_prompt"]


# ==========================================
# 🦢 黑天鹅先知 (Black Swan Prophet)
# ==========================================
class BlackSwanProphetAgent(BaseAgent):
    """
    职责: 绝对冷静的风控官。只关注极端波动率和连续暴跌。
    特权: 如果判定市场存在系统性崩盘风险，直接输出 <VETO_EXECUTED> 强制越过 CIO 终止买入。
    """
    def __init__(self, language: str = "zh"):
        # 权重最高，温度最低(绝对理性)，拥有 VETO 一票否决权
        super().__init__(
            name="Black_Swan_Prophet", 
            weight=1.0, 
            temperature=0.0, 
            veto_power=True
        )
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长拦截：只有在波动率极高或动量极度恶化时才将其唤醒
        volatility = features.get("Volatility_10_Pct", 0.0)
        momentum = features.get("Momentum_5_Pct", 0.0)
        logger.info(f"[BlackSwanProphetAgent]{symbol} Volatility: {volatility:.2f}, Momentum: {momentum:.2f}")
        return volatility > 3.0 or momentum < -4.0

    def get_system_prompt(self) -> str:
        # 🌟 返回对应语言的 System Prompt
        return self.t["bs_sys_prompt"]