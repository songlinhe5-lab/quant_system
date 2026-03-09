import time
import json
import logging
import asyncio
import aiohttp

from src.core.component import BaseComponent
from src.core.models import FillEvent, NotificationEvent, ActionType

logger = logging.getLogger("notification_gateway")

class NotificationProvider(BaseComponent):
    """移动端战略指挥室：异步 Webhook 推送网关 (飞书专属版)"""
    # def __init__(self, event_bus: EventBus, context):
    #     self.event_bus = event_bus
    #     self.config = context.config.get("plugin_configs", {}).get("NotificationProvider", {})
        
    #     # ⚠️ 这里读取配置文件中的 Webhook
    #     self.webhook_url = self.config.get("webhook_url", "https://open.feishu.cn/open-apis/bot/v2/hook/b22b3283-8b6f-4070-a42b-033b9dd3a784")
        
    #     # 异步 HTTP 会话池
    #     self.session = None
    def on_init(self):
        self.config = self.plugin_config.get("NotificationProvider", {})
        self.webhook_url = self.config.get("webhook_url", "https://open.feishu.cn/open-apis/bot/v2/hook/b22b3283-8b6f-4070-a42b-033b9dd3a784")
        self.session = None

    async def startup(self):
        # 建立持久化的异步 HTTP 连接池，大幅提升高频网络效率
        self.session = aiohttp.ClientSession()
        
        # 订阅需要推送到手机的关键事件
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(NotificationEvent, self.on_notification)
        
        if self.webhook_url:
            logger.info("📱 移动端战略指挥室已上线，飞书通道已就绪。")
            # 启动时给自己发一条问候 (⚠️ 注意：这里默认加了 [战报] 前缀防拦截，请根据你的飞书配置自行调整)
            await self._send_feishu(
                title="🚀 [战报] 引擎点火", 
                text="### Quant System 在线\n系统已成功启动，全天候护航协议已激活。",
                level="INFO"
            )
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
        # 注意：这里的 event.message 对应了你在 main.py 里赋的值
        await self._send_feishu(event.title, event.content, getattr(event, 'level', 'INFO'))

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
            f"---\n"
            f"*源自底层 C++ 引擎的绝对确认。*"
        )
        # ⚠️ 加上安全关键词防拦截
        await self._send_feishu(f"💰 [战报] {event.symbol} 成交回报", md_content, "INFO")

    # ==========================================
    # 底层发送引擎 (飞书富文本卡片专版)
    # ==========================================
    async def _send_feishu(self, title: str, text: str, level: str = "INFO"):
        """发送飞书富文本卡片，并强制校验底层业务状态码"""
        if not self.webhook_url or not self.session:
            return

        # 根据级别切换飞书卡片颜色
        template_color = "blue" if level == "INFO" else "red"
        
        payload = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": title  # ⚠️ 飞书的关键词通常校验这里
                    },
                    "template": template_color
                },
                "elements": [
                    {
                        "tag": "div",
                        "text": {
                            "content": text,
                            "tag": "lark_md"  # 支持飞书专属 markdown 语法
                        }
                    }
                ]
            }
        }

        try:
            # 触发非阻塞的异步网络请求，复用 self.session
            timeout = aiohttp.ClientTimeout(total=5.0)
            async with self.session.post(self.webhook_url, json=payload, timeout=timeout) as response:
                
                # 🚨 核心杀招：不要看 HTTP 状态码，直接看飞书吐出来的 JSON 里的 code！
                result = await response.json()
                
                if result.get("code") != 0:
                    # 如果拦截，这里将血淋淋地打印出真实原因 (比如 94000)
                    logger.error(f"❌ 飞书底层拦截! 真实报错码: {result}")
                else:
                    logger.debug(f"📲 [云端投递] {title} -> 真实投递成功!")
                    
        except Exception as e:
            logger.error(f"❌ 网络层投递彻底失败: {e}")