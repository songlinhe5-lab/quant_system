🏆 融合版架构全景：Quant Empire v0.2 完全体
我们将两者的精华合二为一，形成以下四大核心支柱：

支柱一：接口协议层 (The Protocols)
彻底废弃旧的 IProvider。在 src/core/ports.py 中定义明确的职责边界：

IStreamingProvider：被动推送。如 FutuStreamProvider，维持 WebSocket 长连接，毫秒级向总线喷射 TickEvent。

IHistoricalProvider：按需拉取。如策略冷启动时，调用它获取过去 20 天的 K 线完成热机。

INewsProvider：异步轮询。它在底层是主动去外部网站（如财联社、东方财富）拉取数据的，但对上层的策略来说，它表现得像一个“推送流”。每当拉到新新闻，组装成 NewsEvent 推入总线。

支柱二：路由与事件中枢 (The Gateway & Event Bus)
全面消除 Provider 内部的 watch_list 硬编码。系统所有的行为由事件驱动：

行情数据流：策略订阅 HK.00700 -> 网关分配给 Futu -> 极速 Tick 流。

情绪数据流：策略订阅 HK.00700 新闻 -> 网关分配给 AKShareNewsProvider -> 该 Provider 在独立的线程池中每 3 分钟苏醒一次去爬取东方财富 -> 生成 NewsEvent 汇入总线。

支柱三：内部三层引擎 (The Internal Engine - 微观隔离)
在任何一个具体的 Provider（如 FutuStreamProvider）内部，依然严格遵循我们之前的“三层隔离”：

Client：网络 I/O。对于 AKShare，这层必须使用 asyncio.to_thread，否则同步 HTTP 请求会瞬间卡死你的高频交易主循环！

Parser (Adapter)：无状态的流水线。将富途的 Protobuf/DataFrame 转化为标准的 TickEvent。

Provider：包工头。挂载定时器，协调 Client 和 Parser。

支柱四：防盲飞状态机 (The Lifeline State Machine)

不仅是长连接需要心跳，HTTP 轮询也需要。如果 AKShare 连续 3 次请求超时或被封 IP，Provider 必须向总线抛出 ProviderStatusEvent(ERROR)，让风控系统知晓当前系统“失去了新闻视力”。

---------------

🧱 实战骨架：AKShareNewsProvider 的三层隔离实现
现在，让我们把上述理论转化为极其优雅的代码。为了展示清晰，我将这三层的代码合并展示，在你的实际项目中，请将它们分别放入对应的文件夹 (clients/, parsers/, market/)。