# 【移动端通知网关技术手册】

## 1. 核心流程

系统产生关键事件（如成交 FillEvent 或 自定义 NotificationEvent）。

NotificationProvider 订阅并将其转化为 Webhook 协议的 Markdown 载荷。

通过 aiohttp 异步连接池实现非阻塞推送，确保不影响毫秒级交易。

## 2. 运维注意事项

关键词过滤：若手机收不到消息，请检查机器人安全设置是否包含 Quant 或 战报。

发送频率：办公平台机器人通常限制每分钟 20 条，量化系统应避免在 Tick 级别发送通知。

环境隔离：建议仅在 TrdEnv.REAL 或重要的快照阶段开启通知。
