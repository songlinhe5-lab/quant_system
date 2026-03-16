from datetime import datetime
import logging
from typing import Dict, Any

import pytz
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("HeterogeneousAgents")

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

# ==========================================
# 🐺 聪明钱追踪猎犬 (Smart Money Tracker)
# ==========================================
class SmartMoneyTrackerAgent(BaseAgent):
    def __init__(self):
        super().__init__(name="SmartMoney_Tracker", weight=0.8, temperature=0.3, veto_power=False, allowed_tools=["get_options_odds", "get_insider_trades"])

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 只有波动较大或动能极强时才去查期权链（节省 API 开销）
        return abs(features.get("Momentum_5_Pct", 0.0)) > 2.5 or features.get("Volume_Surge_Ratio", 0.0) > 1.5

    def get_system_prompt(self) -> str:
        return (
            "You are the Smart Money Tracker. You follow institutional order flows.\n"
            "You MUST use the 'get_options_odds' AND 'get_insider_trades' tools.\n"
            "CRITICAL RULE 1: If you detect BOTH massive insider buying AND unusually high Call Implied Volatility (IV), institutions are squeezing shorts. You MUST output exactly '<STRONG_OVERRIDE_BUY>'.\n"
            "CRITICAL RULE 2: If you detect massive insider selling AND high Put IV, output '<VETO_EXECUTED>' to block buys.\n"
            "Otherwise, provide a directional bias (BUY/SELL/HOLD) and a 40-word explanation."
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