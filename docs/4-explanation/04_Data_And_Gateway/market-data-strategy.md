# 🛰️ 美股实时行情选型逻辑与混合架构设计

在追求高频、低延迟的实盘环境中，单一的数据源或单一的请求模式（轮询）往往存在瓶颈。本系统采用 “流式优先，轮询兜底” 的混合策略。

---

## 🕵️‍♂️ 深度解析：账本同步的关键时机

在工业级量化系统中，本地账本（`MemoryPortfolio`）只是一个“乐观估计（Optimistic Cache）”，而券商后端的账本才是“绝对真理（Absolute Truth）”。本地账本非常容易发生“对账漂移（Ledger Drift）”，因此我们需要在以下三个关键节点进行强制同步：

**1. 断线重连后 (Reconnection - 极度重要)：**
如果服务器网络波动，富途 OpenD 断开重连。在这断网的几秒钟内，若有订单成交，底层的“成交回报推送”就会丢失。本地账本和真实账本会撕裂，必须在重新连上 OpenD 的瞬间，立刻拉取最新持仓。

**2. 定时巡检防漂移 (Periodic Heartbeat)：**
本地系统在扣减手续费时（如估算滑点、印花税、平台使用费），与券商真实复杂计费引擎存在微小差异。长时间运行后，误差会放大。建议每隔 5~10 分钟，或行情闲时，发起一次强制对账。

**3. 每日开收盘 (Session Boundaries)：**
开盘前同步（处理隔夜除权除息、分红派息、合股拆股造成的持仓变化）；收盘后同步（处理日内结算费用）。

> **最佳实践：** 账本同步逻辑应由 `Portfolio` 插件实现，监听 `AccountSyncEvent`，确保本地与券商账本一致，消除漂移风险。

## 数据源选型逻辑

| 特性 | Alpaca (WebSocket) | Tiingo (WebSocket) | Finnhub (REST) | yfinance (Scraper) |
| :--- | :--- | :--- | :--- | :--- |
| **实时性** | 极高 (实时推送) | 极高 (实时推送) | 中 (轮询延迟) | 低 (延迟/缓存) |
| **频率上限** | 无限 (流式) | 无限 (流式) | 60 次/分钟 | 视网络情况 |
| **覆盖度** | IEX 交易所 | IEX 交易所 | 全市场聚合 | 全市场聚合 |
| **免费档约束** | 仅 IEX 数据 | 仅 1 个并发连接 | 存在限流频率 | 容易被封 IP |
| **架构定位** | 一级主力流 | 核心标的专线 | 二级状态兜底 | 三级最终防线 |

## 混合架构设计：Streaming + Polling Hybrid

系统不再被动地“询问”价格，而是建立一个持久的管道，让市场波动主动“撞击”我们的事件总线。

### 1. 核心设计组件

*   **WebSocket Listener (`Alpaca`/`Tiingo`)**: 负责保持长连接。一旦收到 `Trade` 或 `Quote` 消息，立即将其转化为标准的 `TickEvent` 广播至总线。
*   **Heartbeat Monitor (心跳检测)**: 实时监控长连接状态。如果 WebSocket 发生断连或数据中断超过 30 秒，立即激活备援机制。
*   **REST Polling Fallback (`Finnhub`)**: 作为“降级模式”运行。当流失效时，启动每秒一次的轮询，确保策略大脑不会因为网络抖动而中断决策。

## 插件实现逻辑结构

在 `USMarketGatewayProvider` 内部，我们将逻辑拆解为两个并行的子引擎：

### 1. 流式子引擎 (WebSocket Engine)

利用 `websockets` 库或官方 SDK 实现异步监听：

```python
async def _ws_listener(self):
    async with alpaca.stream.Stream(...) as stream:
        async def handler(data):
            # 将流数据转化为系统 TickEvent
            event = self.convert_to_tick(data)
            self.event_bus.publish(event)
        
        stream.subscribe_trades(handler, "AAPL", "TSLA")
        await stream.run()
```

### 2. 轮询子引擎 (Polling Engine)

作为被动防线，仅在 WebSocket 未就绪或特定指令下激活：

```python
async def _polling_loop(self):
    while self.running:
        if not self.ws_connected: # 只有在 WS 断开时才启动高频轮询
            data = await self._try_finnhub(symbol)
            if data:
                self.event_bus.publish(TickEvent(...))
        await asyncio.sleep(self.interval)
```

## 环境变量与配置规范 (`.env`)

为了保护你的“数字资产”，所有的 Key 必须通过 `.env` 管理，并由 `USMarketGateway` 插件动态加载。

```bash
# 轨道二：执行引擎核心密钥
ALPACA_API_KEY=你的_Alpaca_Key
ALPACA_API_SECRET=你的_Alpaca_Secret
TIINGO_API_TOKEN=你的_Tiingo_Token
FINNHUB_API_KEY=你的_Finnhub_Key
```

## 为什么这套架构能“越级打怪”？

*   **突破频率限制**：WebSocket 不计入“每分钟请求次数”。通过 `Alpaca` 监听 `AAPL`，你每秒可能收到 5-10 个 Tick，这在 REST 模式下是绝对不可能实现的（除非购买几千美金一个月的企业版）。
*   **毫秒级响应**：数据从交易所发出到进入你的 `FeatureEngine`，中间只有一层薄薄的异步解析，响应速度足以支撑剥头皮策略或日内高频决策。
*   **零成本高可用**：利用三个不同平台的免费档，通过“责任链”模式组合。任何一家平台宕机，你的系统都能在 1 秒内完成切换，这种稳定性是许多付费单一源都不具备的。
