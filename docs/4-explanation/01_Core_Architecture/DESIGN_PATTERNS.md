# **🧩 Quant Empire \- 核心设计模式与物理代码映射 (Design Patterns & Mapping)**

本文档旨在为二次开发者提供系统的“寻路字典”（Rosetta Stone）。我们将 Quant Empire 底层的四大核心架构设计理念（Design Patterns），与当前工程代码库中具体的 Python 物理文件进行了一一映射，帮助您快速定位并理解系统的运转机理。

## **🗺️ 一、 四大核心模式流转关系图 (Patterns Interlock)**

这四大模式并非孤立存在，而是紧密咬合，共同构成了系统“高并发、高解耦、高安全”的基石。

```mermaid
graph TD  
    %% \================= 样式字典 \=================  
    classDef pattern fill:#1E293B,stroke:#3B82F6,stroke-width:2px,color:#F8FAFC,rx:10,ry:10  
    classDef file fill:#F8FAFC,stroke:#94A3B8,stroke-width:1px,stroke-dasharray: 5 5,color:#334155

    %% \================= 模式节点 \=================  
    P1(⚡ 异步事件总线模式\\nEvent-Driven) class P1 pattern  
    P2(🔌 微内核装配模式\\nMicrokernel & IoC) class P2 pattern  
    P3(🧮 时序状态机模式\\nSliding Window State) class P3 pattern  
    P4(🛡️ 旁路影子账本模式\\nShadow Ledger) class P4 pattern

    %% \================= 物理文件节点 \=================  
    F1["src/core/event_bus.py\\nsrc/core/models.py"] class F1 file
    F2["src/core/registry.py\\nconfig.yaml"] class F2 file
    F3["src/plugins/strategies/feature_engine.py"] class F3 file
    F4["src/plugins/portfolio/mem_portfolio.py\\nsrc/plugins/risk/risk_pipeline.py"] class F4 file

    %% \================= 映射与流转 \=================  
    P2 -. 动态实例化挂载 .-> P1  
    P1 == 派发 TickEvent ==> P3  
    P1 == 派发 FillEvent ==> P4

    P1 -. 代码映射 .- F1  
    P2 -. 代码映射 .- F2  
    P3 -. 代码映射 .- F3  
    P4 -. 代码映射 .- F4
```

## **⚡ 二、 异步事件总线模式 (Event-Driven Bus)**

**💡 架构概念：**

事件总线是系统的“中枢神经”。各个业务模块（插件）之间“互不相识”，禁止直接的方法调用 (Direct Method Call)。它们仅通过向总线**发布 (Publish)** 或**订阅 (Subscribe)** 特定格式的数据包来进行交流，实现模块间的彻底异步与绝对解耦。

### **💻 核心代码映射 (Code Mapping)**

* **核心引擎引擎本体** ➔ [src/core/event_bus.py](../../../src/core/event_bus.py)
  * **底层机制**：使用 asyncio.Queue 作为高并发的数据缓冲池。包裹了顶层 try-except 防腐层，防止单个回调报错搞崩主循环。  
  * **核心动作**：publish()（广播事件）和 subscribe()（挂载监听器）。  
* **契约载体定义** ➔ [src/core/models.py](../../../src/core/models.py) & [src/plugins/domain_events.py](../../../src/plugins/domain_events.py)
  * **底层机制**：总线上流转的“标准数据包”，全部基于严格的 @dataclass 模型定义。  
  * **生命周期**：TickEvent (行情切片) ➔ SignalEvent (AI 决策) ➔ OrderEvent (物理发单) ➔ FillEvent (成交发票)。

## **🔌 三、 微内核与依赖注入模式 (Microkernel & IoC)**

**💡 架构概念：**

微内核架构主张将系统分为：轻量级的“核心法典 (Kernel)”与负责具体业务的“外设插件 (Plugins)”。数据源、交易策略、风控防火墙、券商通道等均作为独立插件。通过依赖注入 (DI)，系统无需硬编码即可动态热插拔组件。

### **💻 核心代码映射 (Code Mapping)**

* **注册表与加载器** ➔ [src/core/registry.py](../../../src/core/registry.py)
  * **底层机制**：控制反转容器 (IoC)。系统启动时，利用 Python 原生反射机制 (importlib.import_module) 动态加载并实例化插件类，统一接管 startup() 和 shutdown() 生命周期。  
* **全局配置中枢** ➔ config.yaml  
  * **底层机制**：系统的物理遥控器。通过增删 active_plugins 数组，一键切换系统的运行物理拓扑（例如随时卸载 FutuBroker 降级为单纯的行情监控站）。  
* **全局系统上下文** ➔ [src/core/context.py](../../../src/core/context.py)
  * **底层机制**：被微内核注入到每个实例化插件里的上帝句柄 (SystemContext)，提供全局级别的时钟 (clock) 与共享静态配置。

## **🧮 四、 时序特征状态机模式 (Feature State Machine)**

**💡 架构概念：**

原始行情数据（Raw Tick）是瞬息万变且无状态的。特征状态机通过建立“滑动窗口 (Sliding Window)”，将流水的底层数据物理固化为系统的“长期记忆”，并实时提炼出 AI 大模型能够理解的“高维时序特征”（如 MA均线、MACD、波动率）。

### **💻 核心代码映射 (Code Mapping)**

* **状态机本体** ➔ [src/plugins/strategies/feature_engine.py](../../../src/plugins/strategies/feature_engine.py)
  * **核心状态**：内部维护 self.market_data 字典，包含按时间对齐的 pd.DataFrame。  
  * **底层机制**：截断与自动挤出机制 (df.tail(self.max_window))。当最新毫秒级 Tick 流入时，自动执行分钟级 K 线的重绘与聚合，永远维持一个鲜活的滚动记忆体。  
* **静态因子计算库** ➔ [src/plugins/strategies/factor_lib.py](../../../src/plugins/strategies/factor_lib.py) (如有)  
  * **底层机制**：将纯数学特征运算剥离出的静态函数库。负责将 DataFrame 转化为 RSI, Volatility_10_Pct 等绝对数值，组装成 JSON 特征投喂给大模型探员。

## **🛡️ 五、 旁路影子账本模式 (Shadow Ledger)**

**💡 架构概念：**

在高频系统中，风控如果每次发单前都去轮询主数据库或跨组件查询，会导致致命的 I/O 阻塞和 Database Lock。影子账本模式下，资管网关通过监听总线上的“成交发票”，在自身内部独立维护一个极速的只读内存副本。业务代码基于此影子账本进行 O(1) 延迟的核算。

### **💻 核心代码映射 (Code Mapping)**

* **L1 极速内存账本** ➔ [src/plugins/portfolio/mem_portfolio.py](../../../src/plugins/portfolio/mem_portfolio.py)
  * **状态维护**：通过 self.event_bus.subscribe(FillEvent, self.on_fill) 自主倾听全系统的成交回报。  
  * **底层机制**：在内存中实时维护 self.account_data (现金) 和 self.positions (持仓)。采用物理 JIT 锁定机制 (frozen_cash) 控制发单途中的敞口防超买。  
* **风控断头台** ➔ [src/plugins/risk/risk_pipeline.py](../../../src/plugins/risk/risk_pipeline.py) & [src/plugins/risk/rules.py](../../../src/plugins/risk/rules.py)
  * **隔离体现**：风控插件不发起任何网络请求，它基于 OrderContext 提取内存账本传来的极速参数。依靠其中的 NakedShortRule 和 CapitalSizingRule 进行物理阻断。