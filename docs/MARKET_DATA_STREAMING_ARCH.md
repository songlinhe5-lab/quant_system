# 🛰️ 美股实时行情：流式优先与多级退进混合架构

在实盘交易执行（Execution）阶段，行情获取的高频性和稳定性是系统的生命线。本架构通过集成 Alpaca、Tiingo 的 WebSocket 流与 Finnhub 的 REST 接口，实现了“主动推送 + 被动拉取”的双重保障。

## 一、 数据源选型逻辑 (Selection Logic)

为了在不支付昂贵订阅费的前提下获取机构级行情，系统采用以下分层选型：

## 二、 “混合动力”架构设计 (Hybrid Architecture)

系统不再采用单一的轮询模式，而是建立一个持久的“数据管道”。

### 1. 架构示意图逻辑

[第一层：实时流] Alpaca WebSocket 保持长连接，实时推送 Watchlist 中所有标的的 Tick。

[第二层：精准校验] Tiingo WebSocket 专门监听当前有挂单或待成交的标的，提供高精度逐笔数据。

[第三层：降级轮询] 监控程序（Heartbeat）发现 WS 断连时，瞬间激活 Finnhub REST 轮询（1秒/次）。

[第四层：防腐映射] 所有来源的数据经过 USMarketGateway 的防腐层（ACL），统一转化为标准的 TickEvent 投放至 EventBus。

### 2. 状态机切换逻辑 (Failover Mechanism)

## 三、 核心代码结构设计 (Implementation)

在 USMarketGatewayProvider 插件内部，逻辑被拆分为两个并行的执行单元：

### 1. 流式监听单元 (Streaming Engine)

使用异步长连接技术。

责任链隔离：Alpaca 负责广度，Tiingo 负责深度。

心跳维持：内置 keep-alive 机制，防止 VPS 的网络防火墙切断空闲连接。

### 2. 异步轮询单元 (Polling Engine)

频率保护：严格遵守 Finnhub 的 60 RPM 限制，采用令牌桶算法防止触发 429 报错。

线程池保护：对 yfinance 的同步调用使用 asyncio.to_thread 封装，确保不阻塞主事件循环。

## 四、 环境变量安全规范 (.env)

为了确保双轨制架构下的安全性，所有的 Key 统一在实盘 VPS 环境中管理：

## 五、 部署与运行策略

零阻塞启动：系统启动时，网关插件会在后台独立开启两个 Task。一个是 WS 监听，一个是状态监控。

数据归一化：无论数据来自 WebSocket 的 JSON 还是 REST 的响应，进入 EventBus 之前必须通过 convert_to_entity() 函数，清洗掉各家 API 的差异。

成本最优解：通过这套架构，系统在不支付任何月费的前提下，获得了 24 小时监控美股、毫秒级响应实时行情的能力，同时具备了在单个供应商宕机时的自动切换弹性。
