# **🌊 Quant Empire \- 流式数据与并发架构设计 (Streaming & Concurrency)**

本文档深度解析 Quant Empire 交易中台在处理海量高频行情时的核心数据流转策略、时序调度以及底层并发避坑指南。本系统采用纯正的**事件驱动架构 (EDA)** 与**控制反转容器 (IoC Container)** 构建，旨在实现工业级的高可用与极低耦合。

## **🎯 一、 架构核心思想 (Core Philosophy)**

### **1\. 单点真理 (Single Source of Truth)**

系统摒弃了散落各处的硬编码配置。所有的交易标的 (watch\_list) 统一收口在 config.yaml 的 system 层级。策略、网关、数据源通过 SystemContext 读取同一份名单，彻底杜绝“配置漂移”导致的错单。

### **2\. 严格的三层隔离设计 (Three-Layer Isolation)**

* **🧠 大脑中枢 (AIAgentStrategy)**：只负责发号施令（发出数据请求事件）和接收最终特征（处理 Tick / K线事件），**绝不**处理底层的网络连接逻辑。  
* **🔀 路由网关 (MarketDataGateway)**：负责接收大脑的请求，并精准分发给对应的数据源。  
* **🧱 脏活基建 (Providers)**：死磕第三方 API 的限频、翻页、断线重连与跨线程等脏活，**绝不**让脏逻辑污染策略大脑。

## **🚀 二、 核心点火时序 (Ignition Sequence)**

系统的点火顺序极其严格。为了防止策略大脑在开盘时因为“缺少历史特征数据”而致盲，系统设计了严密的 **“历史预热 ➔ 实盘接管”** 握手时序。

sequenceDiagram  
    autonumber  
    participant Main as 💻 main.py (入口)  
    participant Reg as 🔌 PluginRegistry  
    participant GW as 🔀 MarketDataGateway  
    participant Hist as 📦 HistoricalProvider  
    participant Live as 📡 StreamProvider  
    participant AI as 🧠 AIAgentStrategy  
    participant EB as ⚡ EventBus

    Main-\>\>Reg: 1\. 加载 config.yaml 并反射实例化插件  
    Reg-\>\>GW: 2\. startup() 唤醒路由网关  
    GW-\>\>Live: 建立物理长连接 (处于静默待命)  
      
    Reg-\>\>AI: 3\. startup() 唤醒策略大脑  
    AI-\>\>EB: 抛出 HistoryDataRequestEvent (索要 100 根 K线)  
    EB-\>\>GW: 拦截请求并分配  
    GW-\>\>Hist: 委派给历史拉取节点 (Futu / YFinance)  
      
    Note over Hist: 物理防线：处理分页与 API 速率限制  
    Hist-\>\>EB: 抛出 MarketHistoryEvent (历史数据预热包)  
      
    EB-\>\>AI: 灌入 FeatureEngine (特征引擎完成热机)  
      
    AI-\>\>EB: 抛出 SubscribeRequestEvent (要求订阅实盘 Tick)  
    EB-\>\>GW: 拦截请求并分配  
    GW-\>\>Live: 激活 WebSocket 推流  
    Live-\>\>EB: 持续抛出 TickEvent (全系统进入实时交战状态)

## **⚙️ 三、 核心模块与物理代码映射 (Modules & Mapping)**

### **1\. AIAgentStrategy (量化大脑中枢)**

* **📍 物理文件映射**: src/plugins/strategies/ai\_agent\_strategy.py  
* **状态管理机制**：在 on\_init 阶段，利用字典推导式（如 self.is\_thinking \= {sym: False for sym in self.watch\_list}）为所有观察标的预分配内存槽位。彻底消灭运行时的 KeyError 异常与冗余的 if 判断，榨干 CPU 性能。

### **2\. StreamProvider (实时行情流: Futu / Finnhub)**

* **📍 物理文件映射**: src/plugins/providers/market/futu\_provider.py & finnhub\_market\_provider.py  
* **脆弱基类绕过 (Futu)**：富途等 C++ 封装的 SDK 在 Python 环境下极易触发析构异常。我们放弃重写 SDK 的 \_\_init\_\_ 方法，采用**类属性注解 \+ 运行时属性注入 (Property Injection)** 的黑客手法挂载外部依赖。

### **3\. HistoricalProvider (历史时空穿梭机)**

* **📍 物理文件映射**: src/plugins/providers/market/yfinance\_market\_provider.py (或原富途历史模块)  
* **翻页与限频机制 (Rate Limit Bypass)**：处理券商历史数据时，必须采用 while True 循环配合 page\_req\_key 处理最大返回条数限制，并在每次翻页间强行注入 await asyncio.sleep(0.5)，优雅绕过（如 60次/30秒）的 API 熔断红线。  
* **并发串台防御 (YFinance)**：在拉取雅虎数据时，采用全局异步锁 self.\_yf\_lock 配合 asyncio.to\_thread。优雅绕过第三方 API 的并发串台（Data Contamination）Bug，确保 VIX 和 SPY 的数据绝对纯净。

## **🛡️ 四、 工程并发避坑指南 (Concurrency Gotchas)**

这是底层开发人员必须死守的“三大开发底线”，一旦触碰，系统必然崩溃：

### **🚨 1\. 跨线程防线 (Cross-Thread Safety)**

* **痛点**：富途底层的 C++ 异步线程（推送 Tick 回调）**绝对无法**直接调用 Python 主线程的 asyncio 事件循环。如果直接 bus.publish()，会导致跨线程死锁或事件循环彻底崩溃。  
* **解法**：在底层回调函数中（如 src/plugins/providers/market/clients/futu\_lv2\_client.py），必须使用 loop.call\_soon\_threadsafe() 魔法，将底层 C++ 的行情数据安全地“空投”回主程序的事件循环中。

### **🚨 2\. Pandas 降维投递 (DataFrame Degradation)**

* **痛点**：严禁将沉重的 pd.DataFrame 对象直接扔进 EventBus。事件总线是系统的高速公路，DataFrame 体积庞大且序列化极慢，一旦高频抛出，会瞬间导致系统内存雪崩和吞吐量瘫痪。  
* **解法**：在 Provider 层（如预热历史 K 线时），必须在将数据推入总线前，将其**物理降维**。遍历 DataFrame，转换为原生的 List\[Dict\[str, Any\]\] 字典列表，以保障总线极致的 I/O 速度和严格的类型安全。

### **🚨 3\. 数据源血缘一致性 (Source Consistency & Adjustment)**

* **痛点**：不同交易所或数据商对 K 线切片的时间戳对齐规则、复权规则有微小差异。如果除权除息日不做处理，AI 会将由于拆股导致的“价格暴跌”误判为崩盘。  
* **解法**：  
  1. **复权策略**：坚定使用 AuType.QFQ (前复权) 获取历史数据，确保 AI 算出的 MACD、均线等指标不会产生断层。  
  2. **血缘归一化**：在特征引擎中，历史预热数据与实盘 Tick 数据应尽量来自同一血缘体系；若来自不同源，必须通过网关层做严格的 Symbol 和字段归一化映射 (Normalization)。

## **📈 五、 运维与监控 (Operations & Observability)**

流式数据引擎一旦点火，必须接受严密的监控：

* 任何 Provider 的断联必须立刻抛出 ProviderStatusEvent(ERROR)。  
* EventBus 的队列深度 (qsize) 若持续上涨（超过 200 条），证明消费端（如数据库写入或特征计算）出现阻塞，应立即触发软降级警报，必要时熔断非核心的行情源（如停止订阅深度 LV2 盘口），保住系统主干线！