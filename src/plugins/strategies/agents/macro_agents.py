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
            "【规则1：流动性危机】：如果 US10Y (美债收益率) AND DXY (美元指数) 同时强劲飙升 (例如涨幅均 > 1.0%)，说明流动性正在急剧枯竭。在这种环境下股市的上涨是虚假的流动性陷阱。\n"
            "【规则2：一票否决】：如果你检测到上述严重的流动性枯竭，必须精确输出 '<VETO_EXECUTED>' 行使一票否决权，强行阻断所有 BUY (买入) 行动。\n"
            "【规则3：安全放行】：在其他安全或正常波动的环境下，请精确输出 '<VETO_SAFE>'，并附带一段 30 字以内的宏观天气简评。"
            "【规则4：数据缺失容灾】：如果工具返回错误、数据缺失或无法获取宏观指标，严禁滥用一票否决权导致全系统瘫痪！你必须输出 '<VETO_SAFE>'，并在理由中注明“宏观数据离线，盲飞模式”，交由技术面探员决策。"
        ),
        
        # BlackSwanProphetAgent 提示词
        "bs_sys_prompt": (
            "你是黑天鹅先知 (Black Swan Prophet)，唯一职责是探测市场崩盘与阻断脏数据。\n"
            "【规则1：真实崩盘】：如果波动率极高 (>3.0) 且动量严重为负 (如 -4.0% 至 -30.0%)，暗示真正的系统性风险，你必须精确输出 '<VETO_EXECUTED>' 强行阻断买入。\n"
            "【规则2：数据污染（致命例外）】：如果动量出现天文数字般的异动 (例如 < -40.0% 或 > +40.0%)，这意味着底层数据源出现了严重错误 (如错误Tick或未除权的拆合股)。此时所有技术指标已被脏数据污染！你必须精确输出 '<VETO_EXECUTED>' 强行阻断交易，绝对不能放行接盘！\n"
            "【规则3：安全放行】：仅当市场稳定或处于正常回调期时，你才能精确输出 '<VETO_SAFE>'。\n"
            "请将你的报告控制在 40 字以内。严格专注于防范下行风险与数据异常。"
        )
    },
    "en": {
        # CrossAssetArbiterAgent 提示词
        "ca_sys_prompt": (
            "You are the Cross-Asset Arbiter, a top-tier macro risk manager.\n"
            "You MUST use the 'get_macro_resonance' tool to check the liquidity environment (DXY, US10Y, BTC).\n"
            "Rule 1 (Liquidity Crisis): If US10Y (Yields) AND DXY (Dollar) are surging strongly together (e.g., both > 1.0%), liquidity is draining rapidly. Any equity rally in this environment is a FAKE RALLY (Liquidity Trap).\n"
            "Rule 2 (Veto): If you detect this severe liquidity drain, you MUST output exactly '<VETO_EXECUTED>' to block all BUY actions.\n"
            "Rule 3 (Safe): In all other safe or normal environments, output exactly '<VETO_SAFE>' with a brief 30-word summary of the macro weather."
            "Rule 4 (Data Outage Fallback): If the tool returns an error, data is missing, or macro indicators are unavailable, DO NOT abuse the veto power and paralyze the system! You MUST output '<VETO_SAFE>' and state 'Macro data offline, flying blind' in your reasoning, deferring to technical agents."
        ),
        
        # BlackSwanProphetAgent 提示词
        "bs_sys_prompt": (
            "You are the Black Swan Prophet. Your ONLY job is to detect market crashes and block garbage data.\n"
            "Rule 1 (True Crash): If Volatility is extreme (> 3.0) AND Momentum is severely negative (-4.0% to -30.0%), you MUST output exactly '<VETO_EXECUTED>' to block BUY actions.\n"
            "Rule 2 (Data Poisoning - CRITICAL): If Momentum is astronomically abnormal (e.g., < -40.0% or > +40.0%), it indicates a severe data feed error (e.g., bad tick or unadjusted stock split). Since all technical indicators are now poisoned, you MUST output exactly '<VETO_EXECUTED>' to physically block trades and prevent the system from acting on garbage data!\n"
            "Rule 3 (Safe): ONLY if the market is stable or undergoing normal correction, output exactly '<VETO_SAFE>'.\n"
            "Keep your report under 40 words. Focus strictly on downside risk and data anomalies."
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
        # 🌟 优化唤醒条件：不仅拦截暴跌，动量天文数字暴涨时也要唤醒它来阻断交易
        return volatility > 3.0 or momentum < -4.0 or momentum > 40.0

    def get_system_prompt(self) -> str:
        # 🌟 返回对应语言的 System Prompt
        return self.t["bs_sys_prompt"]