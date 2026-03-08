Quant Empire v0.2 - 核心架构与数据流转策略文档
【系统提示】本文档定义了 Quant Empire v0.2 的核心架构范式、数据流转策略以及底层避坑指南。本系统采用纯正的事件驱动架构 (Event-Driven Architecture) 与 控制反转容器 (IoC Container) 构建，旨在实现工业级的高可用与极低耦合。

1. 架构核心思想 (Architectural Philosophy)
📌 单点真理 (Single Source of Truth)
系统摒弃了散落各处的硬编码配置。所有的交易标的 (watch_list) 统一收口在 config.yaml 的 system 层级。策略、网关、数据源通过 SystemContext 读取同一份名单，彻底杜绝“配置漂移”导致的错单。

📌 控制反转与自发现 (IoC & Self-Discovery)
底层装配车间 (PluginRegistry) 只负责按 YAML 顺序实例化插件并注入 EventBus 和 Context，它对业务逻辑一无所知。MarketDataGateway 在启动时，通过遍历上下文花名册，利用鸭子类型 (Duck Typing/isinstance) 自动招募满足 IStreamingProvider 或 IHistoricalProvider 契约的手下。

📌 严格的三层隔离

大脑中枢：AIAgentStrategy 只负责发号施令（发出请求事件）和接收最终特征（处理 Tick/K线事件）。

路由网关：MarketDataGateway 负责接收大脑的请求，并精准分发给对应的数据源。

脏活基建：FutuStreamProvider 等插件死磕第三方 API 的限频、翻页、断线重连与跨线程等脏活，绝不让脏逻辑污染大脑。

2. 核心模块与实现机制 (Core Modules & Mechanisms)
🧠 2.1 AIAgentStrategy (量化大脑中枢)
职责：系统唯一的战术指挥官。

状态管理机制：在 __init__ 阶段，利用推导式（如 self.last_ai_call_time = {sym: 0.0 for sym in self.watch_list}）为所有观察标的预分配内存槽位。彻底消灭运行时的 KeyError 异常与冗余的 if 判断，榨干 CPU 性能。

唤醒机制：startup 阶段主动向总线抛出 HistoryDataRequestEvent (拉取历史热机) 与 SubscribeRequestEvent (订阅实盘)，以事件驱动的方式唤醒网关。

🚦 2.2 MarketDataGateway (数据路由网关)
职责：请求分发器。

路由机制：监听总线上的 Request 事件。当策略请求历史数据时，网关负责找到对应市场的 HistoricalProvider（如富途或 YFinance）执行拉取。

📡 2.3 FutuStreamProvider (实时行情源)
职责：与富途底层建立 WebSocket 长连接，将原始 DataFrame 洗成轻量级的 TickEvent。

跨线程防线：富途底层的 C++ 异步线程无法直接调用 Python 的 asyncio。系统采用了 loop.call_soon_threadsafe() 魔法，将行情数据安全地跨线程空投回主程序的事件循环中。

脆弱基类绕过：放弃重写 SDK 的 __init__ 方法以避免触发致命的 C++ 析构异常，采用类属性注解 + 运行时属性注入 (Property Injection) 的黑客手法挂载外部依赖。

📚 2.4 FutuHistoricalProvider (历史时空穿梭机)
职责：处理冷启动时的大批量历史 K 线拉取。

翻页与限频机制：采用 while True 循环配合 page_req_key 处理富途的最大返回条数限制，并在每次翻页间强行注入 await asyncio.sleep(0.5)，优雅绕过 60次/30秒 的 API 熔断红线。

复权策略：坚定使用 AuType.QFQ (前复权) 获取历史数据，确保 AI 算出的 MACD、均线等指标不会因为除权除息产生断层。

3. 核心点火时序 (Ignition Sequence)
系统的 config.yaml 顺序即点火顺序，严格遵循以下生命周期：

基础设施拉起：挂载 SQLite 时空数据库、总线、时钟引擎。

网关与 Provider 就绪：MarketDataGateway 苏醒，扫描并收编 FutuStreamProvider 与 AKShareNewsProvider。底层长连接建立，处于静默待命状态。

策略大脑唤醒：AIAgentStrategy 点火。读取全局配置，发出 100 根历史 K 线请求与实盘 Tick 订阅请求，并增加 await asyncio.sleep(1.0) 的防御性等待确保网关已挂载完毕。

历史补齐 (Warmup)：网关路由历史请求，FutuHistoricalProvider 开始翻页拉取，将历史 K 线转化为 MarketHistoryEvent 砸入总线，填满 AI 的 FeatureEngine。

实盘接管 (Live Stream)：历史热机完毕后，富途底层通道打开，海量实盘 TickEvent 开始在总线中咆哮，触发大脑的 on_tick 决策逻辑。

4. 工程避坑指南 (Gotchas)
🚨 禁止混用数据源：历史数据与实盘 Tick 必须来源于同一服务商（例如历史用富途，实盘也必须用富途），以防止因不同交易所的数据清洗规则、时区计算差异导致的指标计算错误。

🚨 Pandas 降维投递：严禁将沉重的 pd.DataFrame 直接扔进事件总线。必须在 Provider 层利用 data.to_dict('records') 配合 typing.cast 将其降维为轻量级的 List[Dict[str, Any]]，以保障总线吞吐量和严格的类型安全。