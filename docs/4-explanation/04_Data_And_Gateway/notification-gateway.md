# 📲 移动端通知网关技术手册

本系统设计了一个轻量级、非阻塞的通知网关，旨在将量化交易系统中的关键事件实时推送到移动端，如飞书或钉钉，以便交易员可以随时随地掌握系统状态。

## 核心愿景 (Vision)

*   **关键事件洞察**: 确保交易员不会错过任何重要的交易信号、执行回报或系统异常。
*   **绝对的性能无涉**: 通知过程必须是完全异步且与核心交易循环解耦的，即使通知服务宕机或网络拥堵，也绝不能影响主策略的执行。

## 架构与核心流程 (Architecture & Flow)

系统采用事件驱动的异步推送模型。

```mermaid
graph TD
    A[核心交易引擎] -- 产生 --> B((EventBus));
    B -- 关键事件<br/>(FillEvent, NotificationEvent) --> C[NotificationProvider];
    C -- 格式化为 Markdown --> D{Webhook 载荷};
    D -- HTTP POST --> E((📱 飞书/钉钉机器人));

    style C fill:#10B981,stroke:#059669,color:white
```

1.  **事件产生**: 系统在关键节点（如订单完全成交）会发布一个事件，例如 `FillEvent`，或者策略可以主动发布一个自定义的 `NotificationEvent`。
2.  **订阅与消费**: `NotificationProvider` 是一个专门的插件，它订阅 `EventBus` 上的这两类事件。
3.  **格式化与推送**: 收到事件后，`NotificationProvider` 会将其内容格式化为一个符合飞书/钉钉机器人格式的 Markdown 文本。
4.  **异步发送**: 使用 `aiohttp` 异步连接池，以非阻塞的方式将该 Markdown 载荷通过 Webhook URL 发送出去。

## 消息载荷示例 (Payload Example)

一个典型的成交回报推送到飞书的 JSON 载荷如下：

```json
{
    "msg_type": "interactive",
    "card": {
        "config": {
            "wide_screen_mode": true
        },
        "header": {
            "title": {
                "content": "✅ 订单完全成交回报",
                "tag": "plain_text"
            },
            "template": "green"
        },
        "elements": [
            {
                "tag": "div",
                "text": {
                    "content": "**股票代码**: HK.00700\n**方向**: BUY\n**成交均价**: 380.5 HKD\n**成交数量**: 200 Shares",
                    "tag": "lark_md"
                }
            }
        ]
    }
}
```

## 配置与运维 (Configuration & Ops)

### 1. 机器人安全设置
*   **关键词过滤**: 若手机收不到消息，请检查您在飞书/钉钉后台设置的机器人安全策略。如果开启了关键词过滤，请确保将 “Quant”, “交易”, “战报” 等词语加入白名单。

### 2. 发送频率控制
*   **平台限制**: 办公平台的机器人 Webhook 通常有频率限制（例如，每分钟 20 条）。请避免在高频事件（如 `Tick` 级别）上触发通知，否则会很快达到阈值而被临时封禁。
*   **最佳实践**: 仅在低频但重要的事件上（如 `OrderFilled`, `SignalNotification`, `SystemError`）启用通知。

### 3. 环境隔离
*   **生产环境优先**: 建议仅在 `TrdEnv.REAL` (实盘环境) 或重要的回测（如 `Snapshot` 快照）阶段开启通知，避免在开发和调试时被大量无关信息淹没。
*   **配置开关**: 可以在 `config.yaml` 中设置一个全局开关来启用或禁用 `NotificationProvider`。
