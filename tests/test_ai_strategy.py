import pytest
import asyncio
import aiohttp
from unittest.mock import AsyncMock, MagicMock, patch

from src.core.models import FillEvent, NotificationEvent, SignalEvent, ActionType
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