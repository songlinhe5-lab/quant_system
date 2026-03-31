# **🏛️ Quant Empire \- 系统核心架构与开发总纲 (The Ultimate Architecture)**

本项目采用 **微内核与插件化架构 (Microkernel & Plugin Architecture)**，专为云端无人值守环境设计，完美融合传统数理策略与 AI Agent 大脑。本纲领是整个 Quant Empire 交易中台的最终宪法。

## **🎯 一、 架构核心哲学与物理映射 (Core Philosophy & Mapping)**

量化系统的终极挑战在于控制复杂性。我们通过严格的“物理隔离”与“事件驱动”来确保系统在极端行情下的绝对稳定。

| 核心哲学 | 落地机制 | 对应的核心物理文件 |
| :---- | :---- | :---- |
| **1\. 一切皆插件 (Microkernel)** | 内核代码绝对零业务。外部数据源、风控、策略均以外挂插件形式装配。 | [`src/core/registry.py`](../../../src/core/registry.py) (IoC 容器) [`src/core/component.py`](../../../src/core/component.py) (插件基类) |
| **2\. 异步事件驱动 (EDA)** | 组件间通过内存队列传递标准化数据，彻底解耦。遵循“发后即忘”。 | [`src/core/event`](../../../src/core/event)\_bus.py (异步总线) [`src/core/models.py`](../../../src/core/models.py) (标准事件实体) |
| **3\. AI 能力沙盒化 (Sandbox)** | AI 仅作为认知大脑，必须通过受控工具箱执行动作，输出须经风控拦截。 | [`src/core/agentic`](../../../src/core/agentic)\_tools.py (武器库) [`src/plugins/strategies/ai`](../../../src/plugins/strategies/ai)\_agent\_strategy.py |
| **4\. 防御性与自愈 (Self-Healing)** | 内置防腐层、状态注水(防断电)、全局熔断与长连接池生命周期管理。 | [`src/plugins/portfolio/mem`](../../../src/plugins/portfolio/mem)\_portfolio.py [`src/plugins/risk/risk`](../../../src/plugins/risk/risk)\_pipeline.py |

## **🧩 二、 微内核静态拓扑图 (Static Topology)**

全系统的架构拓扑严格遵循“依赖倒置”原则。业务插件绝不直接互相引用，而是统一依赖内核层的法典（Ports/Models）。

```mermaid
```mermaid
graph TD  
    %% \================= 样式字典 \=================  
    classDef core\_zone fill:#1E293B,stroke:#3B82F6,stroke-width:2px,color:#F8FAFC,rx:10,ry:10  
    classDef plugin\_zone fill:#F8FAFC,stroke:#94A3B8,stroke-width:2px,stroke-dasharray: 5 5,color:#334155,rx:10,ry:10

    classDef hub fill:#F59E0B,stroke:#D97706,stroke-width:4px,color:#FFFFFF,rx:20,ry:20  
    classDef context fill:#8B5CF6,stroke:#6D28D9,stroke-width:2px,color:#FFFFFF  
    classDef standard fill:#3B82F6,stroke:#2563EB,stroke-width:2px,color:#FFFFFF

    classDef data\_node fill:#10B981,stroke:#059669,stroke-width:2px,color:#FFFFFF  
    classDef brain\_node fill:#06B6D4,stroke:#0891B2,stroke-width:2px,color:#FFFFFF  
    classDef risk\_node fill:#EF4444,stroke:#DC2626,stroke-width:2px,color:#FFFFFF  
    classDef exec\_node fill:#F97316,stroke:#EA580C,stroke-width:2px,color:#FFFFFF  
    classDef audit\_node fill:#64748B,stroke:#475569,stroke-width:2px,color:#FFFFFF

    %% \================= 节点定义 \=================  
    subgraph Core \[🛡️ 系统内核层 Core \- 绝对禁区\]  
        EB(((⚡ EventBus\\n异步事件总线)))  
        CTX\[(🧮 SystemContext\\n统一上下文与配置)\]  
        PORTS\[📜 Ports\\n鸭子类型接口法典\]  
        MODELS\[📦 Models\\n标准数据契约实体\]  
    end

    subgraph Plugins \[🧩 插件生态层 Plugins \- 业务沙盒区\]  
        P\[📡 Providers\\n数据源与情报网关\]  
        S\[🧠 Strategies\\n传统数理逻辑策略\]  
        A\[🤖 AI Agents\\n大模型推理大脑\]  
        SK\[🛠️ AI Skills\\n大模型受控动作手\]  
        R{🚨 Risk\\n一票否决权风控网关}  
        B\[🏦 Brokers\\n券商实盘交易通道\]  
        O\[👁️ Observers\\n旁路审计与数据落盘\]  
    end

    %% \================= 连线与依赖 \=================  
    P \-. 遵守 .-\> PORTS  
    S \-. 遵守 .-\> PORTS  
    A \-. 遵守 .-\> PORTS  
    R \-. 遵守 .-\> PORTS  
    B \-. 遵守 .-\> PORTS  
    PORTS \-. 组合 .-\> MODELS

    P \== 1\. 抛出 Tick/News \==\> EB  
    S \== 2\. 抛出 SignalEvent \==\> EB  
    A \-- 调用工具 \--\> SK  
    SK \== 2\. 抛出 SignalEvent \==\> EB  
    EB \-. 派发 Signal .-\> R  
    R \== 3\. 合规放行 OrderEvent \==\> EB  
    EB \-. 派发 Order .-\> B  
    B \== 4\. 抛出 FillEvent \==\> EB  
    EB \-. 派发 Fill 同步资金 .-\> CTX  
    EB \-. 派发 Fill 落盘存档 .-\> O

    class Core core\_zone  
    class Plugins plugin\_zone  
    class EB hub  
    class CTX context  
    class PORTS,MODELS standard  
    class P data\_node  
    class S,A,SK brain\_node  
    class R risk\_node  
    class B exec\_node  
    class O audit\_node

## **🔄 三、 核心流转机制 (Core Event Flow)**

系统没有任何组件会主动调用另一个组件的业务方法。这是一笔交易从“感知行情”到“风控拦截”再到“最终成交”的严密生命周期。

```mermaid
```mermaid
sequenceDiagram  
    autonumber  
    participant P as 📡 Provider (数据源)  
    participant EB as ⚡ EventBus (内核总线)  
    participant AI as 🧠 AI Agent (策略大脑)  
    participant R as 🚨 Risk (风控插件)  
    participant B as 🏦 Broker (券商通道)  
    participant CTX as 💼 Portfolio (内存账本)

    P-\>\>EB: 发布 TickEvent / NewsEvent (标准行情与情报)  
    EB-\>\>AI: 派发事件  
      
    Note over AI: 经过数学计算或 LLM 多轮推理\<br/\>(向 Context 索取时间与持仓)  
    AI-\>\>EB: 发布 SignalEvent (买卖意图)  
      
    EB-\>\>R: 派发 SignalEvent  
    Note over R: 🚨 核心拦截网：\<br/\>检查黑名单、系统熔断、资金额度  
      
    alt 风控不通过 (拦截)  
        R--\>\>EB: 丢弃信号，打出 Warning 日志  
    else 风控通过 (放行)  
        R-\>\>EB: 发布 OrderEvent (真实物理订单)  
    end  
      
    EB-\>\>B: 派发 OrderEvent  
    Note over B: 组装报文，发往 FutuOpenD / 交易所  
      
    B-\>\>EB: 发布 FillEvent (带有真实滑点和手续费的成交发票)  
      
    EB-\>\>CTX: 派发 FillEvent  
    Note over CTX: 精准扣减可用资金，增加真实持仓
```
```

## **📂 四、 工程目录标准 (Directory Structure)**

quant\_empire/  
├── config.yaml                   # \[系统总控\] 决定加载哪些插件与环境拓扑  
├── main.py                       # \[系统启动入口\] 组装 Core \-\> 挂载 Plugins \-\> 启动 EventBus  
├── .env                          # \[本地机密保险箱\] 严禁提交 Git  
├── docs/                         # 📚 文档即代码 (Docs-as-Code) 库  
├── src/  
│   ├── core/                     # 🛡️ 【内核禁区】绝对稳定，严禁混入业务逻辑  
│   │   ├── [`models.py`](../../../src/core/models.py)             # 实体契约定义 (BaseEvent, TickEvent, OrderEvent)  
│   │   ├── event\_bus.py          # 异步发布-订阅总线核心实现  
│   │   └── [`registry.py`](../../../src/core/registry.py)           # 插件反射与生命周期装配引擎  
│   │  
│   └── plugins/                  # 🧩 【插件沙盒区】即插即用，绝对隔离，禁止跨目录 Import  
│       ├── providers/            # 外部数据网关 (Futu\_provider, Finnhub\_news...)  
│       ├── strategies/           # 策略与 AI 脑区 (AIAgentStrategy, FactorLib...)  
│       ├── risk/                 # 风控网关拦截器 (RiskPipeline, Rules...)  
│       ├── portfolio/            # 记账与结算核心 (MemPortfolio, SettlementEngine)  
│       └── brokers/              # 订单执行发报机 (Futu\_broker, AlgoEngine)

## **🤖 五、 给 AI 的开发 SOP (AI Coder Instructions)**

当开发者要求 AI 助手“写一个新功能或新插件”时，必须将以下纪律视为最高优先级：

### **⚡ 四大绝对禁令 (CRITICAL BANS)**

1. **\[不可变内核\]** 绝对禁止修改 [`src/core`](../../../src/core)/ 目录下的任何已有契约。需要新功能，请基于 `ports.py` 中现有的接口去实现外部插件。  
2. **\[零跨域依赖\]** 绝对禁止在 [`src/plugins`](../../../src/plugins)/ 下的一个子目录去直接 `import` 另一个子目录的类实例。组件间通信的唯一合法途径是抛出/订阅 models.py / domain\_events.py 中的事件。  
3. **\[私有状态幻觉\]** 绝对禁止在插件内私自维护“当前时间”或“全局持仓”。获取时间必须调用 context.now\_ts；获取资金必须通过 `AccountSyncEvent` 等标准事件对齐。  
4. **\[同步阻塞致命伤\]** 系统基于 `asyncio`。网络 I/O 必须使用异步库（如 `aiohttp`）。绝对禁止使用 `requests` 或 `time.sleep` 等阻塞主事件循环的代码。若必须调用同步库（如 yfinance），强制使用 await asyncio.to\_thread()。

### **🛠️ 插件开发标准流 (SOP)**

* **Step 1: 认领鸭子类型契约**。插件类必须继承 `BaseComponent`，并实现异步生命周期 `startup()` 和 `shutdown()`。  
* **Step 2: 强类型数据防腐**。接入外部 API 或 LLM JSON 时，捕获一切 `KeyError` 和 `JSONDecodeError`，绝不向内核直接投递脏字典。  
* **Step 3: 生命周期连接池复用**。必须在 startup() 中初始化 `aiohttp.ClientSession` 或 DB 句柄，并在 shutdown() 中优雅释放。禁止在函数内部频繁创建/销毁。  
* **Step 4: 防御性编程**。所有的外部 API 请求必须带有 `timeout` 参数和 `try-except` 块。异常应记录 `logger.error` 并返回安全默认值，绝不能让进程崩溃。  
* **Step 5: 渗透式日志 (Vibe Logging)**。输出核心业务日志时，必须遵循现有风格，附带 Emoji 图标 (如 🚀, 💰, 🚨, ❌)，方便指挥官在终端捕捉瞬间异动。