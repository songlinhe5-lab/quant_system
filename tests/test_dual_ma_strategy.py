import pytest
import asyncio
from unittest.mock import AsyncMock, patch

from src.core.models import TickEvent, StockEntity, SignalEvent, ActionType
from src.plugins.strategies.dual_ma_strategy import DualMAStrategy

@pytest.fixture
async def dual_ma_strategy(event_bus, system_context):
    """挂载双均线策略组件"""
    strategy = DualMAStrategy(event_bus=event_bus, context=system_context)
    
    # 注入测试配置：短均线 5，长均线 20
    system_context.config.setdefault("plugin_configs", {})
    system_context.config["plugin_configs"]["DualMAStrategy"] = {
        "fast_ma": 5,
        "slow_ma": 20,
        "cooldown": 0  # 测试环境取消冷却
    }
    
    strategy.on_init()
    await strategy.startup()
    yield strategy
    await strategy.shutdown()

@pytest.mark.asyncio
async def test_dual_ma_golden_cross(dual_ma_strategy, event_bus):
    """
    ⚔️ 压测：金叉做多逻辑 (Golden Cross)
    场景：通过喂入连续的 Tick 流，自然形成 MA5 向上突破 MA20 的形态。
    """
    emitted_signals = []
    
    async def catch_signal(e: SignalEvent):
        emitted_signals.append(e)
    event_bus.subscribe(SignalEvent, catch_signal)

    # 1. 建立基准面：连续推入 20 根平稳价格的 Tick，让 MA5 和 MA20 均等于 100
    for i in range(20):
        tick = TickEvent(source_plugin="Test", entity=StockEntity(
            symbol="US.AAPL", price=100.0, volume=100, timestamp=i * 300.0
        ))
        await dual_ma_strategy.on_tick(tick)

    # 2. 制造死叉蓄势：推入 5 根下跌的 Tick，拉低 MA5
    for i in range(20, 25):
        tick = TickEvent(source_plugin="Test", entity=StockEntity(
            symbol="US.AAPL", price=80.0, volume=100, timestamp=i * 300.0
        ))
        await dual_ma_strategy.on_tick(tick)

    # 清空可能提前触发的干扰信号
    emitted_signals.clear()

    # 3. 强制金叉：连续推入暴涨的 Tick，强行拉升短期均线突破长期均线
    for i in range(25, 30):
        tick = TickEvent(source_plugin="Test", entity=StockEntity(
            symbol="US.AAPL", price=150.0, volume=100, timestamp=i * 300.0
        ))
        await dual_ma_strategy.on_tick(tick)
        await asyncio.sleep(0.01) # 让权给事件总线处理信号

    # 断言：必定在最后的暴涨阶段触发了 BUY 信号
    assert any(sig.action == ActionType.BUY for sig in emitted_signals), "❌ 策略未能响应金叉买入信号"
    
    buy_signals = [sig for sig in emitted_signals if sig.action == ActionType.BUY]
    assert buy_signals[-1].symbol == "US.AAPL"

@pytest.mark.asyncio
async def test_dual_ma_death_cross(dual_ma_strategy, event_bus):
    """
    ⚔️ 压测：死叉做空/平仓逻辑 (Death Cross)
    场景：通过喂入连续的 Tick 流，自然形成 MA5 向下跌破 MA20 的形态。
    """
    emitted_signals = []
    
    async def catch_signal(e: SignalEvent):
        emitted_signals.append(e)
    event_bus.subscribe(SignalEvent, catch_signal)

    # 1. 建立基准面：连续 20 根平稳 Tick (价格 100)
    for i in range(20):
        tick = TickEvent(source_plugin="Test", entity=StockEntity(
            symbol="US.TSLA", price=100.0, volume=100, timestamp=i * 300.0
        ))
        await dual_ma_strategy.on_tick(tick)

    # 2. 制造金叉蓄势：推入 5 根上涨的 Tick，拉高 MA5
    for i in range(20, 25):
        tick = TickEvent(source_plugin="Test", entity=StockEntity(
            symbol="US.TSLA", price=120.0, volume=100, timestamp=i * 300.0
        ))
        await dual_ma_strategy.on_tick(tick)
        
    emitted_signals.clear()

    # 3. 强制死叉：连续推入暴跌的 Tick，强行砸盘跌穿长期均线
    for i in range(25, 30):
        tick = TickEvent(source_plugin="Test", entity=StockEntity(
            symbol="US.TSLA", price=60.0, volume=100, timestamp=i * 300.0
        ))
        await dual_ma_strategy.on_tick(tick)
        await asyncio.sleep(0.01)

    # 断言：必定触发了 SELL 信号
    assert any(sig.action == ActionType.SELL for sig in emitted_signals), "❌ 策略未能响应死叉卖出信号"