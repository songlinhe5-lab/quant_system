from .base_agent import BaseAgent

class TrendFollowerAgent(BaseAgent):
    """探员 A1：顺势交易狂"""
    def __init__(self):
        # 权重极高(0.9)，极度理性(Temp=0.1)
        super().__init__(name="Trend_Follower", weight=0.9, temperature=0.1)

    def should_wake_up(self, symbol: str, features: dict) -> bool:
        # 作为核心成员，永远参会
        return True 

    def get_system_prompt(self) -> str:
        return (
            "You are an aggressive Trend Following Analyst. "
            "Focus STRICTLY on Moving Averages (MA5, MA20), MACD_Line, MACD_Histogram, and Momentum. "
            "Ignore RSI or overbought warnings. "
            "1. If MAs align upwards and MACD is positive, argue STRONGLY for a BUY.\n"
            "2. If trend is down, argue for SELL.\n"
            "Keep analysis under 40 words. Conclude with a firm directional bias (BUY/SELL/HOLD)."
        )

class MeanReversionAgent(BaseAgent):
    """探员 A2：均值回归师 / 逆势风控官"""
    def __init__(self):
        # 权重较高(0.7)，极其理智(Temp=0.1)
        super().__init__(name="Mean_Reversion_Risk", weight=0.7, temperature=0.1)

    def should_wake_up(self, symbol: str, features: dict) -> bool:
        # 作为核心防御，永远参会
        return True

    def get_system_prompt(self) -> str:
        return (
            "You are a pessimistic Contrarian Analyst and Risk Manager. "
            "Focus STRICTLY on RSI_14, Volume Surges, and potential exhaustion. "
            "Ignore long-term moving averages. "
            "1. If RSI > 65, argue strongly that the asset is OVERBOUGHT and a pullback is imminent (suggest HOLD or SELL to take profit).\n"
            "2. If RSI < 35, suggest a potential bounce.\n"
            "Keep analysis under 40 words. Conclude with a risk warning."
        )

class BreakoutSniperAgent(BaseAgent):
    """探员 A3：动量/突破狙击手 (Phase 2 新增)"""
    def __init__(self):
        # 权重中等(0.6)，情感度偏高(0.4)，极度兴奋于放量
        super().__init__(name="Breakout_Sniper", weight=0.6, temperature=0.4)

    def should_wake_up(self, symbol: str, features: dict) -> bool:
        # 👔 幕僚长指令：平时休眠！只有当成交量比平时放大 2 倍以上时才唤醒！
        vol_surge = features.get("Volume_Surge_Ratio", 1.0)
        return vol_surge >= 2.0

    def get_system_prompt(self) -> str:
        return (
            "You are a hyper-aggressive Breakout Sniper Analyst. "
            "You ONLY care about Volume_Surge_Ratio, Volatility, and Momentum. "
            "If Volume_Surge_Ratio is extremely high (>2.0) and Momentum is positive, scream for a BUY, ignoring all other indicators. "
            "If volume is surging but momentum is negative, argue for SELL. "
            "Keep analysis under 40 words and convey high urgency."
        )