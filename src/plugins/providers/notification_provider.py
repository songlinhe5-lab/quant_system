import time
import json
import logging
import asyncio
import aiohttp

from src.core.event_bus import EventBus
from src.core.models import FillEvent, NotificationEvent, ActionType

logger = logging.getLogger("notification_gateway")

class NotificationProvider:
    """移动端战略指挥室：异步 Webhook 推送网关"""
    def __init__(self, event_bus: EventBus, context):
        self.event_bus = event_bus
        self.config = context.config.get("plugin_configs", {}).get("NotificationProvider", {})
        
        # ⚠️ 请在 config.yaml 中配置你的机器人 Webhook 地址
        self.webhook_url = self.config.get("webhook_url", "https://open.feishu.cn/open-apis/bot/v2/hook/b22b3283-8b6f-4070-a42b-033b9dd3a784")
        
        # 异步 HTTP 会话池
        self.session = None

    async def startup(self):
        # 建立持久化的异步 HTTP 连接池
        self.session = aiohttp.ClientSession()
        
        # 订阅需要推送到手机的关键事件
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(NotificationEvent, self.on_notification)
        
        if self.webhook_url:
            logger.info("📱 移动端战略指挥室已上线，Webhook 通道已就绪。")
            # 启动时给自己发一条问候
            await self._send_markdown("🟢 引擎点火", "### Quant System 在线\n系统已成功启动，全天候护航协议已激活。")
        else:
            logger.warning("⚠️ 移动端指挥室缺少 Webhook URL 配置，推送功能处于休眠状态。")

    async def shutdown(self):
        if self.session:
            await self.session.close()
        logger.info("📱 移动端网关连接已断开。")

    # ==========================================
    # 核心处理逻辑
    # ==========================================
    async def on_notification(self, event: NotificationEvent):
        """处理系统各处发来的通用警报 (如风控拦截、画图战报)"""
        await self._send_markdown(event.title, event.content)

    async def on_fill(self, event: FillEvent):
        """专门处理真实成交单，生成极客风战报推送"""
        action_str = "🟢 买入 (BUY)" if event.action == ActionType.BUY else "🔴 卖出 (SELL)"
        total_value = event.filled_price * event.filled_quantity
        
        # 组装 Markdown 格式的成交发票
        md_content = (
            f"### 🧾 实盘成交凭证\n"
            f"- **标的**：{event.symbol}\n"
            f"- **方向**：{action_str}\n"
            f"- **成交价**：${event.filled_price:.3f}\n"
            f"- **数量**：{event.filled_quantity} 股\n"
            f"- **总金额**：${total_value:,.2f}\n"
            f"- **券商订单号**：{event.order_id}\n"
            f"> *源自底层 C++ 引擎的绝对确认。*"
        )
        await self._send_markdown(f"💰 {event.symbol} 成交回报", md_content)

    # ==========================================
    # 底层发送引擎 (以钉钉 Webhook 为例)
    # ==========================================
    async def _send_markdown(self, title: str, text: str):
        if not self.webhook_url or not self.session:
            return

        payload = {
            "msgtype": "markdown",
            "markdown": {
                "title": title,
                "text": text
            }
        }
        try:
            # 触发非阻塞的异步网络请求
            timeout = aiohttp.ClientTimeout(total=5.0)
            async with self.session.post(self.webhook_url, json=payload, timeout=timeout) as response:
                if response.status == 200:
                    logger.debug(f"📲 [云端投递] {title} -> 投递成功")
                else:
                    logger.error(f"❌ [云端投递] 失败，状态码: {response.status}")
        except Exception as e:
            logger.error(f"❌ [云端投递] 发生网络异常: {str(e)}")