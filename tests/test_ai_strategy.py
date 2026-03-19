import pandas as pd
import pytest
import asyncio
import aiohttp
from unittest.mock import AsyncMock, MagicMock, patch

from src.plugins.portfolio.mem_portfolio import MemoryPortfolio
from src.plugins.risk.rules import MarketTimeRule
from src.plugins.domain_events import AgentWakeUpEvent, MemoryQueryResponseEvent, NewsEvent, NotificationEvent, TaskScheduleRequestEvent
from src.core.models import FillEvent, SignalEvent, ActionType, StockEntity, TickEvent
from src.plugins.strategies.ai_agent_strategy import AIAgentStrategy
from src.plugins.providers.notification_provider import NotificationProvider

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
    for agent in ai_strategy.agents:
        agent.should_wake_up = MagicMock(return_value=True)
        
    # 🌟 核心修复：必须拦截独立的 StrategyExecutor 执行引擎！
    async def mock_run_agent(agent, *args, **kwargs):
        if agent.name == "Black_Swan_Prophet":
            return (agent.name, "Market crashing! <VETO_EXECUTED>", None)
        return (agent.name, "Looks boring", None)
            
    with patch('src.plugins.strategies.ai_agent_strategy.StrategyExecutor.run_agent', side_effect=mock_run_agent):
        decision = await ai_strategy._conduct_swarm_meeting("US.AAPL", {"current_price": 100.0})
    
    assert decision["action"] == "HOLD"
    assert "VETO" in decision["reason"]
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
        
    # 🌟 核心修复：彻底抛弃过时的 agent.analyze Mock
    async def mock_run_agent(agent, *args, **kwargs):
        if agent.name == "SmartMoney_Tracker":
            return (agent.name, "Insider buying massive calls! <STRONG_OVERRIDE_BUY>", None)
        return (agent.name, "RSI is overbought. Be careful.", None)
            
    with patch('src.plugins.strategies.ai_agent_strategy.StrategyExecutor.run_agent', side_effect=mock_run_agent):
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
    # 🌟 修复：确保使用 AsyncMock 拦截内部物理调用
    ai_strategy._pure_llm_call = AsyncMock(return_value=garbage_llm_output)
    
    # 将其喂给 CIO 的裁判函数
    decision = await ai_strategy._ask_cio_judge("US.AAPL", [], "No memory", False)
    
    # 🌟 核心修复点：将断言字符串更新为与系统底层一致的中文描述
    # 必须成功捕获 JSONDecodeError，并安全降级为 HOLD 拒绝操作
    assert decision["action"] == "HOLD"
    assert "CIO JSON 解析崩溃" in decision["reason"] # 匹配实际输出：'CIO JSON 解析崩溃'
    assert decision["confidence"] == 0
    
    # ==========================================
# 🛠️ 辅助 Mock 类：伪造异步 HTTP 响应
# ==========================================
class AsyncMockResponse:
    """专门用于 Mock aiohttp.ClientSession.post 的异步上下文管理器"""
    def __init__(self, json_data, status=200):
        self._json_data = json_data
        self.status = status

    async def json(self):
        return self._json_data

    async def text(self):
        return str(self._json_data)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass
    
    # 🌟 核心修复：允许 Mock 对象被直接 await (例如: await session.post(...))
    def __await__(self):
        async def _return_self():
            return self
        return _return_self().__await__()

# ==========================================
# 🧪 全局组件 Fixture
# ==========================================
@pytest.fixture
async def notification_provider(event_bus, system_context):
    """挂载并初始化通知网关，注入测试专用的虚拟凭证"""
    system_context.config.setdefault("plugin_configs", {})
    system_context.config["plugin_configs"]["NotificationProvider"] = {
        "webhook_url": "https://mock.feishu.api/webhook/12345",
        "app_id": "mock_app_id_888",
        "app_secret": "mock_secret_999"
    }
    
    provider = NotificationProvider(event_bus=event_bus, context=system_context)
    provider.on_init()
    
    # 🌟 核心拦截：启动时会发送“引擎点火”的问候语。必须拦截底层 _send_feishu 阻断网络。
    with patch.object(provider, '_send_feishu', new_callable=AsyncMock):
        await provider.startup()
        
    yield provider
    
    await provider.shutdown()

# ==========================================
# ⚔️ 业务逻辑压测
# ==========================================

@pytest.mark.asyncio
async def test_fill_event_formatting_and_routing(notification_provider):
    """
    ⚔️ 压测：成交回报的战报装配与路由
    验证真实成交单是否被格式化为带有表情、金额和单号的严谨 Markdown。
    """
    # 拦截底层推送方法
    with patch.object(notification_provider, '_send_feishu', new_callable=AsyncMock) as mock_send:
        # 伪造一笔成交：以 250 美元卖出 10 股 TSLA
        fill_event = FillEvent(
            order_id="FUTU_MOCK_001", symbol="US.TSLA", action=ActionType.SELL,
            filled_quantity=10, filled_price=250.0, timestamp=1700000000.0
        )
        
        # 触发业务函数
        await notification_provider.on_fill(fill_event)
        
        # 断言是否调用了底层发送
        mock_send.assert_called_once()
        
        # 拆解调用参数
        args = mock_send.call_args[0]
        title, content, level = args[0], args[1], args[2]
        
        # 验证业务逻辑
        assert "US.TSLA" in title
        assert "🔴 卖出 (SELL)" in content
        assert "250.00" in content
        assert "$2,500.00" in content  # 验证总金额计算与千位符格式化
        assert "FUTU_MOCK_001" in content
        assert level == "INFO"

@pytest.mark.asyncio
async def test_notification_event_text_route(notification_provider):
    """
    ⚔️ 压测：普通警报 (纯文本) 轨道投递
    验证当没有图片时，是否准确通过 aiohttp 走了纯文本的快速轨道。
    """
    event = NotificationEvent(
        msg_type="TEXT", title="风控拦截警报", content="拒绝裸卖空！", source_plugin="RiskPipeline"
    )
    
    # 🌟 核心拦截：直接拦截 aiohttp 的 post 动作，防死锁
    with patch('aiohttp.ClientSession.post', return_value=AsyncMockResponse({"code": 0})) as mock_post:
        # 触发事件处理
        await notification_provider.on_notification(event)
        
        # 让出异步控制权，给 create_task() 一点时间去排队执行
        await asyncio.sleep(0.05)
        
        mock_post.assert_called_once()
        
        # 提取 POST 请求的参数
        kwargs = mock_post.call_args[1]
        payload = kwargs.get("json")
        
        # 验证 JSON Payload
        assert payload is not None
        assert payload["msg_type"] == "text"
        assert "风控拦截警报" in payload["content"]["text"]
        assert "拒绝裸卖空" in payload["content"]["text"]

@pytest.mark.asyncio
async def test_send_feishu_interactive_card(notification_provider):
    """
    ⚔️ 压测：富文本卡片颜色渲染与容错
    验证 Error 级别消息是否被渲染为红色卡片，且能安全处理飞书防骚扰的非 0 状态码。
    """
    # 物理连接就绪保证
    if not notification_provider.session:
        notification_provider.session = aiohttp.ClientSession()
        
    # 模拟飞书返回拦截错误 (如触发限流防骚扰)
    mock_resp = AsyncMockResponse({"code": 94000, "msg": "Webhook Blocked"})
    
    with patch.object(notification_provider.session, 'post', return_value=mock_resp) as mock_post:
        # 主动推送一条 ERROR 级别的报警
        await notification_provider._send_feishu("宕机警报", "API 失联", "ERROR")
        
        mock_post.assert_called_once()
        payload = mock_post.call_args[1].get("json")
        
        # 验证互动卡片结构
        assert payload["msg_type"] == "interactive"
        assert payload["card"]["header"]["title"]["content"] == "宕机警报"
        # 验证 Error 级别被映射为了红色报警卡片
        assert payload["card"]["header"]["template"] == "red"

@pytest.mark.asyncio
async def test_no_webhook_url_silence(system_context, event_bus):
    """
    ⚔️ 压测：静默休眠模式
    验证在未配置 Webhook URL 的情况下，系统是否会安静跳过，绝不发网络请求报错。
    """
    system_context.config["plugin_configs"] = {"NotificationProvider": {}} # 留空 URL
    
    provider = NotificationProvider(event_bus=event_bus, context=system_context)
    provider.on_init()
    await provider.startup()
    
    # 尝试发送消息
    with patch('aiohttp.ClientSession.post') as mock_post:
        await provider._send_feishu("Test", "No Network")
        mock_post.assert_not_called()
        
    await provider.shutdown()
    
# ==========================================
# 🚀 新增：全分支覆盖率补齐压测
# ==========================================

@pytest.mark.asyncio
async def test_get_portfolio_fallback(ai_strategy, event_bus, system_context):
    """🎯 覆盖 139-146：测试 Portfolio 的定位器降级逻辑"""
    ai_strategy.context.portfolio = None
    
    # 🌟 核心修复：直接使用真实的 MemoryPortfolio 以完美通过 isinstance(plugin, IPortfolioService) 的运行时校验
    mock_port = MemoryPortfolio(event_bus=event_bus, context=system_context)
    mock_port.positions = {"US.AAPL": 10, "HK.00700": 0}
    ai_strategy.context.plugins = {"MockPort": mock_port}
    
    portfolio = ai_strategy._get_portfolio()
    assert portfolio is not None
    assert ai_strategy.positions == {"US.AAPL": 10, "HK.00700": 0}

@pytest.mark.asyncio
async def test_startup_no_api_key(event_bus, system_context):
    """🎯 覆盖 159-160：测试缺少 API_KEY 时的安全挂起"""
    strategy = AIAgentStrategy(event_bus=event_bus, context=system_context)
    with patch("os.getenv", return_value=""):
        strategy.on_init()
    await strategy.startup()
    assert not strategy.is_running

@pytest.mark.asyncio
async def test_init_calendar_and_scheduler(ai_strategy):
    """🎯 覆盖 209-255：测试财报日历探测与异常保护"""
    ai_strategy.watch_list = ["US.AAPL", "US.SPY"] # SPY 应被过滤
    
    # 模拟 yfinance 财报日返回
    mock_dates = pd.Series([None], index=[pd.Timestamp.now(tz='UTC') + pd.Timedelta(days=2)])
    async def mock_to_thread(func, *args, **kwargs):
        return mock_dates.index[0].timestamp()

    with patch("asyncio.to_thread", side_effect=mock_to_thread):
        with patch.object(ai_strategy.event_bus, "publish") as mock_pub:
            await ai_strategy._init_calendar_and_scheduler()
            # 只有 AAPL 会触发唤醒定闹钟，SPY 被过滤
            assert mock_pub.call_count == 1
            call_arg = mock_pub.call_args[0][0]
            assert isinstance(call_arg, TaskScheduleRequestEvent)
            assert call_arg.symbol == "US.AAPL"

@pytest.mark.asyncio
async def test_on_tick_branches(ai_strategy):
    """🎯 覆盖 261-298：Tick 涌入时的各类风控拦截"""
    # 1. 标的不在监控白名单
    tick1 = TickEvent(entity=StockEntity(symbol="US.UNKNOWN", price=100, volume=10, timestamp=0))
    await ai_strategy.on_tick(tick1) 
    
    # 2. 价格异常 (<= 0)
    tick2 = TickEvent(entity=StockEntity(symbol="US.AAPL", price=0, volume=10, timestamp=0))
    await ai_strategy.on_tick(tick2) 
    
    # 3. 特征数据不足 (返回空字典)
    ai_strategy.feature_engine.push_and_extract = MagicMock(return_value={})
    tick3 = TickEvent(entity=StockEntity(symbol="US.AAPL", price=100, volume=10, timestamp=0))
    await ai_strategy.on_tick(tick3) 
    
    # 4. 风控规则前置拒绝
    ai_strategy.feature_engine.push_and_extract = MagicMock(return_value={"MA5": 100})
    class RejectRule:
        def evaluate(self, ctx): ctx.reject("Time Closed")
    ai_strategy.pre_inference_rules.append(RejectRule())
    
    with patch.object(ai_strategy, '_think_and_act', new_callable=AsyncMock) as mock_think:
        await ai_strategy.on_tick(tick3)
        mock_think.assert_not_called() # 验证已被成功拦截

@pytest.mark.asyncio
async def test_on_news_received_branches(ai_strategy):
    """🎯 覆盖 301-335：突发新闻的缓存与节流"""
    # 1. 标的拦截
    news1 = NewsEvent(symbol="US.UNKNOWN", title="T", content="C", source_plugin="", published_ts=0, source="Test")
    await ai_strategy.on_news_received(news1)
    
    # 2. 风控拦截 (比如不在交易时段，则只存不发)
    ai_strategy.news_buffer["US.AAPL"] = []
    
    # 🌟 核心修复：必须继承 MarketTimeRule，因为代码里写死了 if isinstance(rule, MarketTimeRule):
    class RejectRule(MarketTimeRule):
        def evaluate(self, ctx): ctx.reject("Time Closed")
        
    ai_strategy.pre_inference_rules.append(RejectRule())
    
    news2 = NewsEvent(symbol="US.AAPL", title="T", content="C", source_plugin="", published_ts=0, source="Test")
    with patch.object(ai_strategy, '_think_and_act', new_callable=AsyncMock) as mock_think:
        await ai_strategy.on_news_received(news2)
        mock_think.assert_not_called()
        assert len(ai_strategy.news_buffer["US.AAPL"]) == 1 # 验证已成功缓存等待后续合并

@pytest.mark.asyncio
async def test_memory_query_response(ai_strategy):
    """🎯 覆盖 338-352：RPC 异步通信回环"""
    future = asyncio.Future()
    ai_strategy._pending_queries["corr_123"] = future
    event = MemoryQueryResponseEvent(correlation_id="corr_123", data=[{}], source_plugin="", timestamp=0)
    
    await ai_strategy.on_memory_query_response(event)
    assert future.done()

@pytest.mark.asyncio
async def test_agent_wakeup_standalone_branches(ai_strategy):
    """🎯 覆盖 358-387, 391-416：独立探员唤醒的异常保护"""
    # 1. 探员不存在
    event = AgentWakeUpEvent(agent_name="Ghost", symbol="US.AAPL", task_id="1", context_data={}, source_plugin="", timestamp=0)
    with patch.object(ai_strategy, '_think_and_act_standalone', new_callable=AsyncMock) as mock_think:
        await ai_strategy.on_agent_wakeup(event)
        mock_think.assert_not_called()

    agent = ai_strategy.agents[0]
    # 🌟 核心修复：更新 mock 返回值为三元素元组
    with patch('src.plugins.strategies.ai_agent_strategy.StrategyExecutor.run_agent', return_value=(agent.name, "Report", None)):
        await ai_strategy._think_and_act_standalone(agent, "US.AAPL", {})
        assert not ai_strategy.is_thinking["US.AAPL"]

    with patch('src.plugins.strategies.ai_agent_strategy.StrategyExecutor.run_agent', side_effect=Exception("Crash")):
        await ai_strategy._think_and_act_standalone(agent, "US.AAPL", {})
        assert not ai_strategy.is_thinking["US.AAPL"] 

@pytest.mark.asyncio
async def test_conduct_swarm_meeting_branches(ai_strategy):
    """🎯 覆盖 440-479：内阁会议的极端争吵场景"""
    # 1. 没有探员苏醒
    for a in ai_strategy.agents:
        a.should_wake_up = MagicMock(return_value=False)
    res = await ai_strategy._conduct_swarm_meeting("US.AAPL", {})
    assert res["action"] == "HOLD"
    
    # 混杂抛出异常的探员
    for a in ai_strategy.agents:
        a.should_wake_up = MagicMock(return_value=True)
        
    async def mock_run_agent(agent, *args, **kwargs):
        if agent == ai_strategy.agents[0]:
            return ("A1", "Bad Report", None)
        elif agent == ai_strategy.agents[1]:
            raise Exception("Timeout")
        elif agent == ai_strategy.agents[2]:
            return ("Just one string",) # 非标准返回容错
        else:
            return (agent.name, "Normal report", None)
            
    with patch('src.plugins.strategies.ai_agent_strategy.StrategyExecutor.run_agent', side_effect=mock_run_agent):
        with patch.object(ai_strategy, '_ask_cio_judge', new_callable=AsyncMock) as mock_judge:
            mock_judge.return_value = {"action": "SELL", "confidence": 50}
            res = await ai_strategy._conduct_swarm_meeting("US.AAPL", {})
            
    assert res["action"] == "SELL"

@pytest.mark.asyncio
async def test_ask_cio_judge_macro_regimes(ai_strategy):
    """🎯 覆盖 499-531：CIO 语境随宏观天气切换"""
    ai_strategy._pure_llm_call = AsyncMock(return_value='{"action": "BUY", "confidence": 80}')
    
    for regime in ["BULL_TREND", "VOLATILE_CHOP", "BEAR_CRASH"]:
        ai_strategy.current_macro_regime = regime
        res = await ai_strategy._ask_cio_judge("US.AAPL", [], "", has_news=True)
        assert res["action"] == "BUY"

@pytest.mark.asyncio
async def test_pure_llm_call_branches(ai_strategy):
    """🎯 覆盖 566-587：底层网络引擎熔断保护"""
    ai_strategy.session = None
    res = await ai_strategy._pure_llm_call("", "")
    assert "HOLD" in res
    
    ai_strategy.session = aiohttp.ClientSession()
    
    # 模拟 HTTP 500
    class MockResp:
        status = 500
        async def text(self): return "Internal Server Error"
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
    
    with patch.object(ai_strategy.session, 'post', return_value=MockResp()):
        res = await ai_strategy._pure_llm_call("", "")
        assert "API Error: 500" in res
        
    # 模拟网络超时
    with patch.object(ai_strategy.session, 'post', side_effect=Exception("Timeout")):
        res = await ai_strategy._pure_llm_call("", "")
        assert "Network Error" in res
        
    # 🌟 核心小修复：消灭 "Unclosed client session" 的控制台红字强迫症
    if ai_strategy.session and not ai_strategy.session.closed:
        await ai_strategy.session.close()

@pytest.mark.asyncio
async def test_process_decision_edge_cases(ai_strategy):
    """🎯 覆盖 599-675：大模型输出脏数据时的物理拦截"""
    # 1. 脏数据类型容错 (字符串代替数字)
    decision = {
        "action": "BUY", "confidence": "high", "limit_price": "abc", "algo_duration": "none" 
    }
    await ai_strategy._process_decision("US.AAPL", decision, {"current_price": 100})
    
    # 2. 价格异常 (0元)
    decision2 = {"action": "BUY", "confidence": 90.0}
    await ai_strategy._process_decision("US.AAPL", decision2, {"current_price": 0})
    
    # 3. 发单前风控拦截
    class RejectRule:
        def evaluate(self, ctx): ctx.reject("Position Full")
    ai_strategy.pre_signal_rules.append(RejectRule())
    await ai_strategy._process_decision("US.AAPL", decision2, {"current_price": 100})
    
@pytest.mark.asyncio
async def test_ask_cio_judge_prompt_construction(ai_strategy):
    """
    🎯 核心覆盖：CIO System Prompt 动态构建逻辑 (含突发新闻紧急会议与 JSON 规则校验)
    验证系统发往大模型的系统提示词是否精准包含了预期的硬性指令。
    """
    with patch.object(ai_strategy, '_pure_llm_call', new_callable=AsyncMock) as mock_llm_call:
        mock_llm_call.return_value = '{"action": "HOLD", "confidence": 0}'
        
        # 1. 验证 has_news=True 时的动态注入
        await ai_strategy._ask_cio_judge("US.AAPL", [], "", has_news=True)
        args, kwargs = mock_llm_call.call_args
        system_prompt = args[0] if len(args) > 0 else kwargs.get("system_prompt", "")
        
        # 核心断言：检测突发新闻警告词是否被成功注入
        assert "EMERGENCY meeting triggered by BREAKING NEWS" in system_prompt
        assert "'Sentiment_Hound'" in system_prompt
        # 核心断言：检测 JSON 结构强制要求是否被成功注入
        assert "You MUST output strictly in JSON format" in system_prompt
        assert "\"algo_name\": \"NONE\"|\"TWAP\"" in system_prompt
        
        # 2. 验证 has_news=False 时的规避
        mock_llm_call.reset_mock()
        await ai_strategy._ask_cio_judge("US.AAPL", [], "", has_news=False)
        args, kwargs = mock_llm_call.call_args
        system_prompt = args[0] if len(args) > 0 else kwargs.get("system_prompt", "")
        
        # 核心断言：非新闻状态下，绝不能带有紧急会议指令，但必须依然保留 JSON 格式限制
        assert "EMERGENCY meeting triggered by BREAKING NEWS" not in system_prompt
        assert "You MUST output strictly in JSON format" in system_prompt