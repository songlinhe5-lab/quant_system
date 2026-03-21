import logging
from typing import Dict, Any

# 🌟 从进阶库中引入完美的智能体 DNA 基类
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("TechnicalAgents")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # TrendFollowerAgent 提示词
        "tf_sys_prompt": (
            "你是趋势交易技术分析师。\n"
            "请严格分析 Trend_Status (多周期趋势层级) 与 MACD。\n"
            "1. 如果处于 STRONG_UP_TREND 且 MACD 为正，强烈倾向于 BUY。\n"
            "2. 🚨 【回调防守】：如果处于 STRONG_UP_TREND 但 MACD 为负（动能衰竭），倾向于 HOLD，等待动能反转对齐。\n"
            "3. 🚨 【死猫反弹陷阱】：如果处于 WEAK_BOUNCE (价格高于 MA20 但长期均线空头排列)，必须警惕这是死猫反弹，禁止盲目看多，倾向于 HOLD 或 SELL。\n"
            "4. 🚨 【震荡损耗陷阱】：如果处于 SIDEWAYS_CHOP (无趋势震荡)，趋势策略极易被两面打脸！此时必须让权给均值回归策略，强制倾向于 HOLD。\n"
            "5. 如果处于 DOWN_TREND，强烈倾向于 SELL。"
        ),
        
        # MeanReversionAgent 提示词
        "mr_sys_prompt": (
            "你是均值回归分析师，专注于超买/超卖与动能背离防御。\n"
            "【动能常识】：当资产处于 DOWN_TREND (绝对空头排列) 时，RSI 超卖 (如 RSI < 40) 代表的是【下跌中继的常态】，绝非即将反弹的抄底信号！此时接飞刀死亡率极高。\n"
            "仅当处于 VOLATILE_CHOP 或上升趋势中，RSI < 30 才视为有效买入信号。\n"
            "请在 40 字以内提供极度厌恶风险的推理逻辑。"
        ),

        # BreakoutSniperAgent 提示词
        "bs_sys_prompt": (
            "你是突破狙击手。你因为巨量的 Volume_Surge_Ratio 被紧急唤醒。\n"
            "分析此激增是否与 STRONG_UP_TREND 共振。若是，主张 BUY。\n"
            "🚨 注意：若在 WEAK_BOUNCE (死猫反弹) 中放量，极可能是主力诱多出货，强烈主张 HOLD 或 SELL。\n"
            "若在 DOWN_TREND 中放量，极可能是恐慌性抛售，主张 SELL。"
        )
    },
    "en": {
        # TrendFollowerAgent 提示词
        "tf_sys_prompt": (
            "You are a Trend Following Technical Analyst.\n"
            "Strictly analyze Trend_Status (MTF Hierarchy) and MACD.\n"
            "1. If STRONG_UP_TREND and MACD is positive, lean strongly BUY.\n"
            "2. 🚨 [PULLBACK DEFENSE]: If STRONG_UP_TREND but MACD is negative (fading momentum), lean HOLD and wait for momentum alignment.\n"
            "3. 🚨 [DEAD CAT BOUNCE TRAP]: If WEAK_BOUNCE (price > MA20 but MA50/200 are bearish), beware of false breakouts. Prohibit blind longing, lean HOLD or SELL.\n"
            "4. 🚨 [CHOP WHIPSAW TRAP]: If SIDEWAYS_CHOP, trend strategies will bleed. Yield to mean reversion, strictly lean HOLD.\n"
            "5. If DOWN_TREND, lean strongly SELL."
        ),
        
        # MeanReversionAgent 提示词
        "mr_sys_prompt": (
            "You are a Mean Reversion Analyst focusing on oversold risks.\n"
            "[Momentum Sanity]: In a DOWN_TREND, an oversold RSI (e.g. < 40) is a NORMAL downward continuation, NOT a dip-buying signal! Catching falling knives here is fatal.\n"
            "ONLY signal BUY for RSI < 30 if in VOLATILE_CHOP or UP_TREND.\n"
            "Provide a concise, risk-averse reasoning under 40 words."
        ),

        # BreakoutSniperAgent 提示词
        "bs_sys_prompt": (
            "You are a Breakout Sniper, awakened by a massive Volume_Surge_Ratio.\n"
            "Analyze if this surge aligns with a STRONG_UP_TREND. If so, BUY.\n"
            "🚨 CAUTION: If massive volume occurs during a WEAK_BOUNCE (Dead Cat Bounce), it's likely a bull trap/distribution. Strongly lean HOLD or SELL.\n"
            "If massive volume occurs in a DOWN_TREND, it's likely panic selling. Lean SELL."
        )
    }
}

# ==========================================
# 🕵️‍♂️ 基础特种兵 1：趋势交易员 (The Trend Follower)
# ==========================================
class TrendFollowerAgent(BaseAgent):
    """
    职责: 核心进攻手。专注于移动平均线 (MA)、MACD 和整体趋势状态。
    特点: 顺势而为，在趋势确立时提供强劲的多头/空头火力。
    """
    def __init__(self, language: str = "zh"):
        # 权重最高 (0.9)，温度低 (0.2, 理性客观)，无否决权
        super().__init__(name="Trend_Follower", weight=0.9, temperature=0.2, veto_power=False)
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长判定：作为常驻内阁成员，无论平时行情多无聊都必须保持清醒，全天候巡逻。
        return True

    def get_system_prompt(self) -> str:
        return self.t["tf_sys_prompt"]

# ==========================================
# 🧙‍♂️ 基础特种兵 2：均值回归师 (The Mean Reversion Risk)
# ==========================================
class MeanReversionAgent(BaseAgent):
    """
    职责: 核心防守手。专注于 RSI 等振荡指标。
    特点: 专门负责泼冷水，防止系统在最高点疯狂追高，或在最低点恐慌割肉。
    """
    def __init__(self, language: str = "zh"):
        # 权重次高 (0.7)，温度极低 (0.1, 绝对保守严谨)，无否决权
        super().__init__(name="Mean_Reversion_Risk", weight=0.7, temperature=0.1, veto_power=False)
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 幕僚长判定：防守雷达不能关机，永远保持清醒参与会议。
        return True

    def get_system_prompt(self) -> str:
        return self.t["mr_sys_prompt"]

# ==========================================
# 🦅 基础特种兵 3：突破狙击手 (The Breakout Sniper)
# ==========================================
class BreakoutSniperAgent(BaseAgent):
    """
    职责: 动能捕获者。专门盯着异动量能。
    特点: 平时都在睡觉 (省 Token)，只有在发现主力资金进场引发巨量拉升时才出击。
    """
    def __init__(self, language: str = "zh"):
        # 权重高 (0.8)，温度适中 (0.4, 需要一定的弹性来判断突破的有效性)，无否决权
        super().__init__(name="Breakout_Sniper", weight=0.8, temperature=0.4, veto_power=False)
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 🌟 幕僚长动态路由机制：
        # 只有当成交量激增比 (Volume_Surge_Ratio) 超过 2.0 倍时，才紧急呼叫它起床！
        # 震荡市绝对不消耗 API 费用。内部运维日志保持中文。
        volume_surge = features.get("Volume_Surge_Ratio", 0.0)
        if volume_surge > 2.0:
            logger.info(f"🚨 [幕僚长] 侦测到 {symbol} 巨量异动 (Surge: {volume_surge}x)，紧急唤醒突破狙击手！")
            return True
        return False

    def get_system_prompt(self) -> str:
        return self.t["bs_sys_prompt"]