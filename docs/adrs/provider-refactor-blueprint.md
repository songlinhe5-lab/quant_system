# 🏆 Provider Refactor Blueprint (Quant Empire v0.2)

This document outlines the refactoring of the data provider architecture to a more robust, decoupled, and event-driven model. It introduces a clear separation of concerns through defined interfaces and an internal three-layer structure for each provider.

## 核心架构四大支柱 (The Four Pillars)

```mermaid
graph TD
    subgraph "支柱一: 接口协议层 (Protocols)"
        A[IStreamingProvider]
        B[IHistoricalProvider]
        C[INewsProvider]
    end

    subgraph "支柱二: 路由与事件中枢"
        D(Event Bus)
        E[Gateway]
        A & B & C --> E;
        E --> D;
        F(Strategy) -- Subscribes --> D;
    end
    
    subgraph "支柱三: 内部三层引擎 (Provider Internals)"
        G[Provider] -- Coordinates --> H(Parser);
        H -- Uses --> I(Client);
        I -- IO --> J((External API));
    end

    subgraph "支柱四: 防盲飞状态机"
        K(Provider) -- on Error --> L(ProviderStatusEvent);
        L --> D;
    end
```

### 支柱一：接口协议层 (The Protocols)

彻底废弃旧的 `IProvider`。在 `src/core/ports.py` 中定义明确的职责边界，将单一、臃肿的接口拆分为三个独立的协议：

*   **`IStreamingProvider`**: 负责被动推送。
    *   **例子**: `FutuStreamProvider`.
    *   **职责**: 维持 `WebSocket` 长连接，毫秒级向事件总线 (`EventBus`) 发射 `TickEvent`。
*   **`IHistoricalProvider`**: 负责按需拉取。
    *   **例子**: `YFinanceHistoricalProvider`.
    *   **职责**: 在策略冷启动或数据预热时，调用它获取过去 N 天的 K 线数据。
*   **`INewsProvider`**: 负责异步轮询。
    *   **例子**: `AKShareNewsProvider`.
    *   **职责**: 在独立的线程池中主动轮询外部网站（如财联社），但对上层策略表现得像一个“推送流”。每当拉取到新新闻，就组装成 `NewsEvent` 推入总线。

### 支柱二：路由与事件中枢 (The Gateway & Event Bus)

全面消除 Provider 内部的 `watch_list` 硬编码。系统的所有行为由事件驱动，实现请求与执行的完全解耦。

*   **行情数据流**: 策略订阅 `HK.00700` 的行情 -> 网关 (`Gateway`) 将请求动态分配给 `FutuStreamProvider` -> `Provider` 建立连接并开始推送 `TickEvent`。
*   **情绪数据流**: 策略订阅 `HK.00700` 的新闻 -> 网关分配给 `AKShareNewsProvider` -> 该 `Provider` 在独立的线程池中每 3 分钟轮询一次 -> 抓取到新数据后生成 `NewsEvent` 汇入总线。

### 支柱三：内部三层引擎 (The Internal Engine)

在任何一个具体的 `Provider`（如 `FutuStreamProvider` 或 `AKShareNewsProvider`）内部，严格遵循三层隔离模式，确保职责单一且易于测试：

*   **`Client`**: 负责网络 I/O。
    *   **要点**: 对于同步阻塞的库（如大多数基于 `requests` 的爬虫），这层必须使用 `asyncio.to_thread` 进行封装，否则会瞬间卡死高频交易的主事件循环！
*   **`Parser` (Adapter)**: 负责无状态的数据转换。
    *   **职责**: 将五花八门的原始数据（如富途的 `Protobuf`/`DataFrame`，或网页 HTML）转化为系统内部标准的实体（如 `TickEvent`, `NewsEvent`）。
*   **`Provider`**: 充当“包工头”。
    *   **职责**: 挂载定时器或监听器，协调 `Client` 和 `Parser`，管理生命周期，并将最终的标准化实体推送到 `EventBus`。

### 支柱四：防盲飞状态机 (The Lifeline State Machine)

不仅是 `WebSocket` 长连接需要心跳，`HTTP` 轮询也需要。

*   **核心逻辑**: 如果 `AKShareNewsProvider` 连续 3 次请求超时或被封 IP，`Provider` 必须向总线抛出 `ProviderStatusEvent(status='ERROR')`。
*   **目的**: 让风控系统和运维人员能立即知晓当前系统“失去了新闻视力”，从而触发相应的降级或报警逻辑。
