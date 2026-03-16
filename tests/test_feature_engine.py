
from typing import cast
from unittest.mock import MagicMock

import pytest
import pandas as pd
from datetime import datetime, timezone, timedelta
from src.plugins.domain_events import CorporateActionEvent
from src.plugins.strategies.ai_agent_strategy import AIAgentStrategy
from src.core.models import StockEntity
from src.plugins.strategies.feature_engine import FeatureEngine

def test_feature_engine_insufficient_data():
    """
    ⚔️ 边界压测：K线数量不足时的静默容错
    断言：数据少于 20 根时，必须返回空字典，防止抛出 IndexError 或算出 NaN
    """
    engine = FeatureEngine(max_window=20)
    
    # 喂入一根 Tick，使用 pd.Timestamp 保证解析精准
    tick = StockEntity(symbol="US.NVDA", price=100.0, volume=10, timestamp=cast(float, pd.Timestamp("2024-01-01 10:00:00")))
    features = engine.push_and_extract(tick)
    
    # 因为只有 1 根 K 线，远不足以计算 MA20，应当返回空字典
    assert features == {}

def test_feature_engine_tick_aggregation():
    """
    ⚔️ 聚合压测：验证 Tick 能否正确合成 5 分钟 K 线
    """
    engine = FeatureEngine(max_window=20)
    
    # 🌟 核心修复：摒弃直接使用 float 时间戳，避免 Pandas 内部 to_datetime(float) 的秒/纳秒推导歧义！
    # 采用直观的 pd.Timestamp 对象，保证 floor('5min') 的行为绝对精准且安全。
    base_ts = pd.Timestamp("2024-01-01 10:00:00").timestamp()
    
    # 模拟在同一个 5 分钟内的连续震荡 Tick
    ticks = [
        StockEntity(symbol="HK.03690", price=100.0, volume=10, timestamp=base_ts+10),
        StockEntity(symbol="HK.03690", price=105.0, volume=20, timestamp=base_ts+60),
        StockEntity(symbol="HK.03690", price=95.0,  volume=30, timestamp=base_ts+120),
        StockEntity(symbol="HK.03690", price=102.0, volume=40, timestamp=base_ts+299)
    ]
    
    for t in ticks:
        engine.push_and_extract(t)
        
    # 此时这 4 根 Tick 全在 current_bars 里，market_data 为空
    assert len(engine.market_data.get("HK.03690", pd.DataFrame())) == 0
    
    # 🌟 关键修复：推入第 5 根跨越 5 分钟边界的 Tick，迫使上一根 K 线收口并压入 market_data
    trigger_tick = StockEntity(symbol="HK.03690", price=103.0, volume=50, timestamp=base_ts+305)
    engine.push_and_extract(trigger_tick)
    
    df = engine.market_data["HK.03690"]
    
    # 断言：上一根 K 线终于落盘了！
    assert len(df) == 1
    
    # 断言：K线的高开低收计算是否绝对准确
    latest_candle = df.iloc[-1] # 使用 -1 永远获取最新一根
    assert latest_candle['open_price'] == 100.0
    assert latest_candle['high_price'] == 105.0
    assert latest_candle['low_price'] == 95.0
    assert latest_candle['close_price'] == 102.0

def test_feature_engine_trend_calculation():
    """
    ⚔️ 逻辑压测：提供一组虚构的历史上涨 K 线，断言引擎能算出 UP_TREND
    """
    engine = FeatureEngine(max_window=25)
    
    # 伪造 25 根稳步上涨的 K 线
    mock_history = []
    base_price = 100.0
    base_ts = pd.Timestamp("2024-01-01 10:00:00") 
    
    for i in range(25):
        mock_history.append({
            "timestamp": cast(float, base_ts + pd.Timedelta(minutes=5 * i)), 
            "open_price": base_price + i,
            "high_price": base_price + i + 1,
            "low_price": base_price + i - 1,
            "close_price": base_price + i,
            "volume": 1000
        })
        
    engine.bulk_load("US.TSLA", mock_history)
    
    # 推入最新一根 tick 触发计算
    latest_tick = StockEntity(
        symbol="US.TSLA", price=130.0, volume=500, 
        timestamp=cast(float, base_ts + pd.Timedelta(minutes=5 * 26))
    )
    features = engine.push_and_extract(latest_tick)
    
    assert features != {}
    assert features["Trend_Status"] == "UP_TREND"
    # MA5 必然大于 MA20
    assert features["MA5"] > features["MA20"]
    
@pytest.fixture
def populated_feature_engine():
    """预先填装好未复权历史数据的特征引擎"""
    engine = FeatureEngine(max_window=20)
    symbol = "US.NVDA"
    
    # 模拟历史数据，NVDA 在除权前价格为 400.0
    # 除权日定在 2024-06-10 12:00:00 (UTC)
    base_ts = pd.Timestamp("2024-06-09 10:00:00", tz='UTC')
    
    history_data = []
    for i in range(10):
        history_data.append({
            "timestamp": (base_ts + pd.Timedelta(days=i)).timestamp(),
            "open_price": 400.0, "high_price": 410.0, "low_price": 390.0, "close_price": 400.0,
            "volume": 1000
        })
    engine.bulk_load(symbol, history_data)
    return engine, symbol

def test_feature_engine_split_adjustment(populated_feature_engine):
    """
    ⚔️ 数学压测：1拆4 的拆合股 (Stock Split) 物理前复权
    场景：历史价格为 400。除权日发送 1拆4 事件。
    断言：历史价格全部被精确切分为 100，成交量翻 4 倍为 4000。
    """
    engine, symbol = populated_feature_engine
    
    # 发布除权日位于最后一天之后的事件
    ex_ts = pd.Timestamp("2024-06-20 00:00:00", tz='UTC').timestamp()
    
    event = CorporateActionEvent(
        symbol=symbol, action_type="SPLIT", value=4.0, ex_timestamp=ex_ts
    )
    
    engine.apply_corporate_action(event)
    
    # 断言：所有的历史价格都已经被降维打击到 100
    df = engine.market_data[symbol]
    assert df['close_price'].iloc[0] == 100.0
    assert df['high_price'].iloc[-1] == 102.5
    assert df['volume'].iloc[0] == 4000

def test_feature_engine_dividend_adjustment(populated_feature_engine):
    """
    ⚔️ 数学压测：现金派息 (Dividend) 的物理前复权
    场景：历史价格为 400。除息日派息 20 元。
    断言：计算复权乘数 (400 - 20) / 400 = 0.95。历史价格被同比例缩减为 380。
    """
    engine, symbol = populated_feature_engine
    ex_ts = pd.Timestamp("2024-06-20 00:00:00", tz='UTC').timestamp()
    
    event = CorporateActionEvent(
        symbol=symbol, action_type="DIVIDEND", value=20.0, ex_timestamp=ex_ts
    )
    
    engine.apply_corporate_action(event)
    
    df = engine.market_data[symbol]
    assert df['close_price'].iloc[-1] == pytest.approx(380.0)

@pytest.mark.asyncio
async def test_ai_strategy_corporate_action_handling(event_bus, system_context):
    """
    ⚔️ 链路压测：AI 大脑对于复权事件的内存清洗响应
    验证收到复权事件后，特征缓存是否被无情抹去。
    """
    strategy = AIAgentStrategy(event_bus=event_bus, context=system_context)
    strategy.on_init()
    
    # 模拟 AI 大脑已经计算过一次特征，脑海里留下了未复权的旧数据
    strategy.latest_features["US.AAPL"] = {"RSI": 70.0, "current_price": 500.0}
    strategy.feature_engine.apply_corporate_action = MagicMock()
    
    event = CorporateActionEvent(
        symbol="US.AAPL", action_type="SPLIT", value=5.0, ex_timestamp=1700000000.0
    )
    
    await strategy.on_corporate_action(event)
    
    # 1. 验证特征引擎的复权动作被触发
    strategy.feature_engine.apply_corporate_action.assert_called_once_with(event)
    
    # 2. 验证大模型的“短期记忆”已被强行清空，下一个 Tick 将重新计算
    assert strategy.latest_features["US.AAPL"] == {}