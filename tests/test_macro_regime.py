import pytest
from src.plugins.strategies.macro_regime_engine import MathRegimeEvaluator

@pytest.mark.asyncio
async def test_math_regime_evaluator_bear_crash():
    """
    ⚔️ 宏观判定压测：黑天鹅崩盘判定
    """
    evaluator = MathRegimeEvaluator()
    
    # 🌟 核心修复：为数学规则匹配所需的完整计算条件
    # SPY MA5 必须真实跌穿 MA20，否则引擎无法认同崩盘
    features = {
        "US.SPY": {"Trend_Status": "DOWN_TREND", "MA5": 90.0, "MA20": 100.0},
        "US.^VIX": {"current_price": 35.0}
    }
    
    regime = await evaluator.evaluate("MACRO_TRANSITION", features, 1700000000.0)
    # 断言：必须立刻拉响防空警报
    assert regime == "BEAR_CRASH"

@pytest.mark.asyncio
async def test_math_regime_evaluator_bull_trend():
    """
    ⚔️ 宏观判定压测：高确信牛市判定
    """
    evaluator = MathRegimeEvaluator()
    
    # 模拟特征：VIX 处于 12 (极度贪婪安全)，大盘多头排列
    features = {
        "US.SPY": {"Trend_Status": "UP_TREND"},
        "US.^VIX": {"current_price": 12.0}
    }
    
    regime = await evaluator.evaluate("VOLATILE_CHOP", features, 1700000000.0)
    # 断言：必须切换为全军突击态
    assert regime == "BULL_TREND"