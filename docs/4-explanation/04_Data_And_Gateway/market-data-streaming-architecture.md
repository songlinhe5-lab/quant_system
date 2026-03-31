# 🛰️ 美股实时行情：流式优先与多级退进混合架构

在实盘交易执行（Execution）阶段，行情获取的高频性和稳定性是系统的生命线。本架构通过集成 `Alpaca`、`Tiingo` 的 WebSocket 流与 `Finnhub` 的 REST 接口，实现了“主动推送 + 被动拉取”的双重保障。

## 数据源选型逻辑 (Selection Logic)

为了在不支付昂贵订阅费的前提下获取机构级行情，系统采用以下分层选型：

| 特性 | Alpaca (WebSocket) | Tiingo (WebSocket) | Finnhub (REST) | yfinance (Scraper) |
| :--- | :--- | :--- | :--- | :--- |
| **实时性** | 极高 (实时推送) | 极高 (实时推送) | 中 (轮询延迟) | 低 (延迟/缓存) |
| **频率上限** | 无限 (流式) | 无限 (流式) | 60 次/分钟 | 视网络情况 |
| **覆盖度** | IEX 交易所 | IEX 交易所 | 全市场聚合 | 全市场聚合 |
| **免费档约束** | 仅 IEX 数据 | 仅 1 个并发连接 | 存在限流频率 | 容易被封 IP |
| **架构定位** | 一级主力流 | 核心标的专线 | 二级状态兜底 | 三级最终防线 |

## “混合动力”架构设计 (Hybrid Architecture)

系统不再采用单一的轮询模式，而是建立一个持久的“数据管道”，让市场波动主动“撞击”我们的事件总线。

### 1. 架构分层逻辑

1.  **[第一层：实时流]** `Alpaca` WebSocket 保持长连接，实时推送 Watchlist 中所有标的的 Tick。
2.  **[第二层：精准校验]** `Tiingo` WebSocket 专门监听当前有挂单或待成交的标的，提供高精度逐笔数据。
3.  **[第三层：降级轮询]** 监控程序（Heartbeat）发现 WS 断连时，瞬间激活 `Finnhub` REST 轮询（1秒/次）。
4.  **[第四层：防腐映射]** 所有来源的数据经过 `USMarketGateway` 的防腐层（ACL），统一转化为标准的 `TickEvent` 投放至 `EventBus`。

### 2. 状态机切换逻辑 (Failover Mechanism)

网关内部维护一个简单的状态机来管理连接状态和数据源切换：

*   **`STREAMING`**: 默认状态。`Alpaca` 和/或 `Tiingo` 的 WebSocket 连接正常，数据流式推送到事件总线。
*   **`POLLING_FALLBACK`**: 当 `Heartbeat` 监控到 WebSocket 连接中断时，状态切换到此。系统立即启动对 `Finnhub` 的高频轮询，以保证关键标的的行情不中断。
*   **`RECONNECTING`**: 在 `POLLING_FALLBACK` 状态下，系统会定期尝试重连 WebSocket。一旦连接恢复，状态切回 `STREAMING`，并停止轮询。

## 核心代码结构设计 (Implementation)

在 `USMarketGatewayProvider` 插件内部，逻辑被拆分为两个并行的执行单元：

### 1. 流式监听单元 (Streaming Engine)

*   **技术栈**: 使用 `websockets` 或 `aiohttp` 库实现异步长连接。
*   **责任链隔离**: `Alpaca` 负责广度（监控整个 watchlist），`Tiingo` 负责深度（精准监控持仓/挂单标的）。
*   **心跳维持**: 内置 `keep-alive` 机制，定时向服务器发送 PING 帧，防止云服务商的防火墙切断空闲连接。

### 2. 异步轮询单元 (Polling Engine)

*   **频率保护**: 严格遵守 `Finnhub` 的 60 RPM（Requests Per Minute）限制，可采用令牌桶算法（Token Bucket）防止触发 `429 Too Many Requests` 报错。
*   **线程池保护**: 对 `yfinance` 等同步库的调用，应使用 `asyncio.to_thread` 进行封装，确保其 IO 操作不会阻塞 `asyncio` 的主事件循环。

## 环境变量安全规范 (`.env`)

为了确保双轨制架构下的安全性，所有的 API Key 严禁硬编码，统一在实盘服务器的环境变量中管理。

```bash
# .env.example
# Market Data Providers
ALPACA_API_KEY="YOUR_ALPACA_KEY"
ALPACA_API_SECRET="YOUR_ALPACA_SECRET"
TIINGO_API_TOKEN="YOUR_TIINGO_TOKEN"
FINNHUB_API_KEY="YOUR_FINNHUB_KEY"
```

## 部署与运行策略

*   **零阻塞启动**: 系统启动时，`MarketDataGateway` 插件会在后台独立开启两个 `asyncio.Task`。一个是 `WebSocket` 监听器集群，一个是连接状态监控器。这种“后台任务”模式确保了数据网关的任何网络波动都不会阻塞策略执行的主线程。
*   **数据归一化**: 无论数据来自 `WebSocket` 的 JSON 推送还是 `REST` 的 HTTP 响应，在进入 `EventBus` 之前，都必须通过一个 `convert_to_entity()` 函数。该函数负责将五花八门的原始数据清洗、映射并统一为系统内部标准的 `Tick` 或 `Quote` 实体，实现与上游数据源的完全解耦。
*   **成本最优解**: 通过这套架构，系统在不支付任何月费的前提下，获得了 24x7 监控美股全市场、毫秒级响应活跃行情的强大能力，同时具备了在单个供应商宕机时的秒级自动切换弹性，实现了零成本高可用。
