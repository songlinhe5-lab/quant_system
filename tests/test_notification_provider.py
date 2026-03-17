import pytest
import asyncio
import aiohttp
from unittest.mock import AsyncMock, mock_open, patch

from src.plugins.domain_events import NotificationEvent
from src.core.models import FillEvent, ActionType
from src.plugins.providers.notification_provider import NotificationProvider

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
    
@pytest.mark.asyncio
async def test_notification_image_route_success(notification_provider):
    """
    ⚔️ 压测：富文本战报 (IMAGE) 的全链路成功投递
    包含获取 Token、上传本地图片和最终卡片投递的完整 3 步网络操作验证。
    """
    event = NotificationEvent(
        msg_type="IMAGE", title="技术图表分析", content="发现强阻力位。", 
        source_plugin="ChartGen", image_path="dummy_chart.png"
    )
    
    # 智能路由 Mock: 根据请求 URL 返回不同的飞书接口响应
    async def side_effect_post(url, **kwargs):
        if "tenant_access_token" in url:
            return AsyncMockResponse({"tenant_access_token": "mocked_super_token"})
        elif "im/v1/images" in url:
            return AsyncMockResponse({"data": {"image_key": "img_v2_f88b"}})
        else: # 最终的 Webhook 投递
            return AsyncMockResponse({"code": 0, "msg": "ok"})
            
    with patch('aiohttp.ClientSession.post', side_effect=side_effect_post) as mock_post, \
         patch("builtins.open", mock_open(read_data=b"fake_image_bytes")):
        
        await notification_provider.on_notification(event)
        await asyncio.sleep(0.05) # 让步给 asyncio.create_task
        
        # 必须发起了整整 3 次 POST 请求！
        assert mock_post.call_count == 3
        
        # 验证最后一次请求（Webhook投递）的组装格式
        final_call_kwargs = mock_post.call_args_list[-1][1]
        payload = final_call_kwargs.get("json")
        assert payload["msg_type"] == "post"
        assert payload["content"]["post"]["zh_cn"]["title"] == "技术图表分析"
        assert payload["content"]["post"]["zh_cn"]["content"][1][0]["image_key"] == "img_v2_f88b"
    
@pytest.mark.asyncio
async def test_notification_image_route_fallback(notification_provider):
    """
    ⚔️ 压测：富文本战报 (IMAGE) 降级保护机制
    当获取 Token 成功但传图失败时，必须退化为纯文本广播，绝不能丢失战报数据！
    """
    event = NotificationEvent(
        msg_type="IMAGE", title="断网警报", content="网络已断开", 
        source_plugin="Sys", image_path="missing.png"
    )
    
    # 🌟 核心修复：模拟飞书 API 报错逻辑
    # 我们让 Token 获取成功，但让图片上传接口报错 (不返回 image_key)。
    # 这样代码就能安全度过文件 open 阶段，顺利滑入最后的 else 降级分支！
    async def side_effect_post_fail(url, **kwargs):
        if "tenant_access_token" in url:
            return AsyncMockResponse({"tenant_access_token": "mocked_fallback_token"})
        elif "im/v1/images" in url:
            return AsyncMockResponse({"code": 9999, "msg": "API Limit", "data": {}})
        else:
            return AsyncMockResponse({"code": 0, "msg": "ok"})
            
    # 🌟 必须 Mock builtins.open，否则文件不存在会抛出 FileNotFoundError，直接跳到最外层 except 导致降级代码被绕过！
    with patch('aiohttp.ClientSession.post', side_effect=side_effect_post_fail) as mock_post, \
         patch("builtins.open", mock_open(read_data=b"fake_image_bytes")):
        
        await notification_provider.on_notification(event)
        await asyncio.sleep(0.05)
        
        # 验证完整的三步回环：1. 取Token(成功) -> 2. 传图(失败) -> 3. Webhook(降级纯文本成功)
        assert mock_post.call_count == 3
        
        final_call_kwargs = mock_post.call_args_list[-1][1]
        payload = final_call_kwargs.get("json")
        
        # 验证最后一步发出的确确实实是 text 降级包，并且携带有图像的路径追溯信息
        assert payload["msg_type"] == "text"
        assert "断网警报" in payload["content"]["text"]
        assert "missing.png" in payload["content"]["text"]

@pytest.mark.asyncio
async def test_send_to_feishu_exception(notification_provider):
    """
    ⚔️ 压测：全局断网熔断保护 (on_notification 轨道)
    """
    event = NotificationEvent(msg_type="TEXT", title="A", content="B", source_plugin="C")
    
    # aiohttp 抛出底层连接断开异常
    with patch('aiohttp.ClientSession.post', side_effect=aiohttp.ClientError("Network down!")):
        await notification_provider.on_notification(event)
        await asyncio.sleep(0.05)
        # 不应抛出异常使主线程崩溃

@pytest.mark.asyncio
async def test_send_feishu_exception(notification_provider):
    """
    ⚔️ 压测：全局断网熔断保护 (_send_feishu 轨道)
    """
    if not notification_provider.session:
        notification_provider.session = aiohttp.ClientSession()
        
    # session.post 抛出底层断开异常
    with patch.object(notification_provider.session, 'post', side_effect=Exception("Timeout Boom!")):
        await notification_provider._send_feishu("Test", "Test", "INFO")
        # 不应抛出异常使主线程崩溃
