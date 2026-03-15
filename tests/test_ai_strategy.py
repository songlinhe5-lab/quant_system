import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from src.core.models import SignalEvent, ActionType
from src.plugins.strategies.ai_agent_strategy import AIAgentStrategy

class MockPortfolio:
    """伪造极速内存账本"""
    @property
    def global_positions(self): return {"US.AAPL": 0, "HK.00700": 0}
    @property
    def global_buying_power(self): return 1000000.0

@pytest.fixture
async def ai_strategy(event_bus, system_context):
    """挂载并初始化策略大脑，注入测试所需的环境配置"""
    system_context.portfolio = MockPortfolio()
    system_context.config["system"] = {
        "watch_list": ["US.AAPL", "HK.00700"], 
        "lot_sizes": {"US.AAPL": 1, "HK.00700": 100}
    }
    system_context.config["plugin_configs"]["AIAgentStrategy"] = {
        "model_name": "test-model",
        "max_position_limit": 500, # 最大敞口设定为 500
        "signal_cooldown": 0.1,    # 测试环境调低冷却
        "poll_interval": 0.1
    }
    
    # 🌟 核心修复 1：时间旅行沙盒。
    # 强行注入一个“永远处于开盘态”的时钟，防止 MarketTimeRule 在非交易时段或周末运行测试时拦截信号！
    class MockClock:
        @property
        def now(self):
            from datetime import datetime, timezone
            # 2024-01-08 是周一。美东 10:00 AM -> UTC 15:00
            return datetime(2024, 1, 8, 15, 0, 0, tzinfo=timezone.utc)
            
    system_context.clock = MockClock()
    
    strategy = AIAgentStrategy(event_bus=event_bus, context=system_context)
    strategy.on_init()
    
    # 🌟 屏蔽会发出真实网络请求的日历调度器，防阻塞测试
    with patch.object(strategy, '_init_calendar_and_scheduler', new_callable=AsyncMock):
        await strategy.startup()
        
    yield strategy
    
    # 🌟 核心修复 2：生命周期闭环。
    # 测试结束后必须优雅关闭组件，释放 aiohttp ClientSession 防止 "Unclosed client session" 报错！
    await strategy.shutdown()

@pytest.mark.asyncio
async def test_process_decision_signal_emission(ai_strategy, event_bus):
    """
    ⚔️ 压测：CIO 决策转译器
    验证从大模型返回的 JSON 决策字典，能否被正确组装成带有算法标签、价格和整手规整的 SignalEvent。
    """
    emitted_signals = []
    
    async def catch_signal(e: SignalEvent):
        emitted_signals.append(e)
    event_bus.subscribe(SignalEvent, catch_signal)

    # 模拟 CIO 吐出的标准决策字典
    decision = {
        "action": "BUY",
        "reason": "Strong breakout setup on MACD.",
        "confidence": 85.0,
        "order_type": "LIMIT",
        "limit_price": 155.0,
        "algo_name": "TWAP",
        "algo_duration": 1800
    }
    features = {"current_price": 150.0}

    # 主动调用解析器
    await ai_strategy._process_decision("US.AAPL", decision, features)
    
    # 让出时间切片确保总线路由完毕
    await asyncio.sleep(0.01)

    assert len(emitted_signals) == 1, "❌ [信号丢失] 决策解析失败或被风控法则错误拦截"
    sig = emitted_signals[0]
    assert sig.symbol == "US.AAPL"
    assert sig.action == ActionType.BUY
    assert sig.confidence_score == 85.0
    assert sig.algo_name == "TWAP"
    assert sig.algo_duration == 1800
    assert sig.limit_price == 155.0
    # 苹果一手1股，最大敞口500，应发 500 股
    assert sig.suggested_quantity == 500

@pytest.mark.asyncio
async def test_black_swan_veto_override(ai_strategy):
    """
    ⚔️ 压测：黑天鹅探员一票否决特权 (VETO Power)
    断言只要有一个高优先级的探员吼出 <VETO_EXECUTED>，系统直接放弃汇总，原地返回 HOLD 降级！
    """
    # 🌟 核心修复：强行 Mock 探员的苏醒逻辑与分析逻辑
    for agent in ai_strategy.agents:
        # 强制所有探员进入会场，避免因特征不足导致黑天鹅“缺勤”
        agent.should_wake_up = MagicMock(return_value=True)
        
        if agent.name == "Black_Swan_Prophet":
            agent.analyze = AsyncMock(return_value=(agent.name, "Market crashing! <VETO_EXECUTED>"))
        else:
            agent.analyze = AsyncMock(return_value=(agent.name, "Looks boring"))
            
    # 触发内部会议流转
    decision = await ai_strategy._conduct_swarm_meeting("US.AAPL", {"current_price": 100.0})
    
    # 验证是否直接触发了阻断
    assert decision["action"] == "HOLD"
    
    # 🌟 核心修复：采用模糊关键词检查，兼容“VETO (Crash Protection)”等进阶提示文字
    reason = decision["reason"]
    assert "VETO" in reason
    assert "Black_Swan_Prophet" in reason
    assert decision["confidence"] == 100 

@pytest.mark.asyncio
async def test_smart_money_override_buy(ai_strategy):
    """
    ⚔️ 压测：聪明钱追踪猎犬一票做多特权 (STRONG OVERRIDE)
    验证当出现极端逼空期权或严重内幕买入时，无脑超越技术面执行突击。
    """
    for agent in ai_strategy.agents:
        # 🌟 核心修复：同样需要强制唤醒！
        # 否则该探员会因为传入的 features 缺少 Momentum 或 Volume 异动而拒绝苏醒，导致会议返回 HOLD。
        agent.should_wake_up = MagicMock(return_value=True)
        
        if agent.name == "SmartMoney_Tracker":
            agent.analyze = AsyncMock(return_value=(agent.name, "Insider buying massive calls! <STRONG_OVERRIDE_BUY>"))
        else:
            agent.analyze = AsyncMock(return_value=(agent.name, "RSI is overbought. Be careful."))
            
    decision = await ai_strategy._conduct_swarm_meeting("US.AAPL", {"current_price": 100.0})
    
    assert decision["action"] == "BUY"
    assert "OVERRIDE BUY" in decision["reason"]
    assert "SmartMoney_Tracker" in decision["reason"]
    assert decision["confidence"] == 95

@pytest.mark.asyncio
async def test_llm_fallback_json_error(ai_strategy):
    """
    ⚔️ 压测：大模型吐出乱码与烂 JSON 时的静默容错保护
    大模型总有抽风的时候，不能因为它吐了段 MarkDown 文本就导致整个 Python 进程挂掉！
    """
    # Mock 最底层的 LLM 物理请求，返回一段无法解析成 Dict 的垃圾字符串
    garbage_llm_output = "```json\n This is totally not a valid json \n```"
    ai_strategy._pure_llm_call = AsyncMock(return_value=garbage_llm_output)
    
    # 将其喂给 CIO 的裁判函数
    decision = await ai_strategy._ask_cio_judge("US.AAPL", [], "No memory", False)
    
    # 必须成功捕获 JSONDecodeError，并安全降级为 HOLD 拒绝操作
    assert decision["action"] == "HOLD"
    assert "CIO JSON Error" in decision["reason"]
    assert decision["confidence"] == 0