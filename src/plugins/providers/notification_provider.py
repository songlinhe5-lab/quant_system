import time
import json
import logging
import asyncio
import aiohttp

from src.plugins.domain_events import NotificationEvent
from src.core.component import BaseComponent
from src.core.models import FillEvent, ActionType

logger = logging.getLogger("notification_gateway")

class NotificationProvider(BaseComponent):
    """移动端战略指挥室：异步 Webhook 推送网关 (飞书专属版)"""
    def on_init(self):
        self.webhook_url = self.plugin_config.get("webhook_url", "")
        # 🌟 获取飞书凭证
        self.app_id = self.plugin_config.get("app_id", "")
        self.app_secret = self.plugin_config.get("app_secret", "")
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
        self.event_bus.unsubscribe(FillEvent, self.on_fill)
        self.event_bus.unsubscribe(NotificationEvent, self.on_notification)
        if self.session:
            await self.session.close()
        logger.info("📱 移动端网关连接已断开。")

    # ==========================================
    # 核心处理逻辑
    # ==========================================
    async def on_notification(self, event: NotificationEvent):
        """处理系统各处发来的通用警报 (如风控拦截、画图战报)"""
        # 注意：这里的 event.message 对应了你在 main.py 里赋的值
        # await self._send_feishu(event.title, event.content, getattr(event, 'level', 'INFO'))
        
        if not self.webhook_url:
            return

        # 交给独立协程去发，绝对不卡顿主行情流水
        asyncio.create_task(self._send_to_feishu(event))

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
        
    async def _send_to_feishu(self, event: NotificationEvent):
        try:
            async with aiohttp.ClientSession() as session:
                # 轨道 A：发送纯文本
                if event.msg_type != "IMAGE" or not event.image_path:
                    payload = {
                        "msg_type": "text",
                        "content": {"text": f"[{event.title}]\n{event.content}"}
                    }
                    await session.post(self.webhook_url, json=payload)
                    return

                # 轨道 B：发送高级图文战报
                # 1. 换取 Token
                token_url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
                token_resp = await session.post(token_url, json={"app_id": self.app_id, "app_secret": self.app_secret})
                token_data = await token_resp.json()
                tenant_token = token_data.get("tenant_access_token")

                if not tenant_token:
                    logger.error(f"❌ 飞书 Token 获取失败，请检查 app_id: {token_data}")
                    return

                # 2. 上传二进制图片
                upload_url = "https://open.feishu.cn/open-apis/im/v1/images"
                headers = {"Authorization": f"Bearer {tenant_token}"}
                
                with open(event.image_path, 'rb') as f:
                    data = aiohttp.FormData()
                    data.add_field('image_type', 'message')
                    data.add_field('image', f, filename='report.png', content_type='image/png')
                    
                    img_resp = await session.post(upload_url, headers=headers, data=data)
                    img_data = await img_resp.json()
                    image_key = img_data.get("data", {}).get("image_key")

                # 3. 将 image_key 发送到 Webhook 机器人
                if image_key:
                    rich_payload = {
                        "msg_type": "post",
                        "content": {
                            "post": {
                                "zh_cn": {
                                    "title": event.title,
                                    "content": [
                                        [{"tag": "text", "text": event.content}],
                                        [{"tag": "img", "image_key": image_key}]
                                    ]
                                }
                            }
                        }
                    }
                    await session.post(self.webhook_url, json=rich_payload)
                    logger.debug(f"📲 [云端投递] 战报图像已成功抵达移动端！")
                else:
                    # 🚨 降级通道：Token 缺失或失败，退化为文本，带上本地路径
                    logger.warning("⚠️ 飞书凭证缺失或传图失败，降级为纯文本广播...")
                    fallback_payload = {"msg_type": "text", "content": {"text": f"[{event.title}]\n{event.content}\n\n(附图生成在云端: {event.image_path})" }}
                    await session.post(self.webhook_url, json=fallback_payload)

        except Exception as e:
            logger.error(f"❌ 飞书推送总线熔断: {e}")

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