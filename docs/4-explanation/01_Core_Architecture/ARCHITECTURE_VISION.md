# **🏛️ Quant Empire \- 架构演进与状态流转白皮书 (Architecture Vision)**

在极高频的量化交易系统中，数据流与状态的一致性是系统生死的关键。本文档深度解析 Quant Empire 为什么彻底抛弃传统的数据库轮询模式，转而采用 **事件溯源 (Event Sourcing)** 与 **本地影子状态机 (Local Shadow State)** 架构，以及该架构为未来分布式演进铺平的道路。

## **🌊 一、 核心设计哲学：流与状态的分离**

**绝对纪律：数据库（持久化层）是系统的“旁观者”和“归档档案馆”，绝不可以作为业务组件（如 Broker 与 Agent）之间的通信桥梁！**

### **1\. 传统反模式 (Database as a Bridge)**

* **流程**：FutuBroker 收到成交 ➔ 写入 SQLite/Redis ➔ AIAgentStrategy 每隔 1 秒去查询 SQLite 获取最新仓位。  
* **致命缺陷**：  
  * **延迟极高**：磁盘 I/O 加上轮询间隔，会导致毫秒级甚至秒级的延迟。在这个间隙，行情已瞬息万变。  
  * **锁竞争 (Lock Contention)**：高频 Tick 触发时，读写锁会严重拖垮系统性能，甚至导致 Database Locked 崩溃。

### **2\. 现代机构级模式 (EventBus as the Only Bridge)**

* **流程**：FutuBroker 收到成交 ➔ 仅向 EventBus 广播 FillEvent 和 PositionSyncEvent。  
* **多路分发解耦**：  
  * **大脑层**：AIAgentStrategy 监听到事件 ➔ 纳秒级更新自己内存中的 self.positions (用于极速决策)。  
  * **存储层**：DataRecorder 监听到同一个事件 ➔ 异步写入 SQLite (仅用于盘后分析和系统重启后的状态恢复)。

## **🗺️ 二、 状态流转拓扑图 (Data Flow Diagram)**

通过以下拓扑图可以清晰看出，数据库完全被旁路化（Bypass），不阻碍任何实时交易主干线的极速流转。

```mermaid
graph TD  
    %% \================= 样式字典 \=================  
    classDef core fill:#1E293B,stroke:#3B82F6,stroke-width:2px,color:#F8FAFC  
    classDef active fill:#10B981,stroke:#059669,stroke-width:2px,color:#FFFFFF  
    classDef memory fill:#8B5CF6,stroke:#6D28D9,stroke-width:2px,color:#FFFFFF  
    classDef storage fill:#64748B,stroke:#475569,stroke-width:2px,color:#FFFFFF,stroke-dasharray: 5 5

    %% \================= 节点定义 \=================  
    B\[🏦 FutuBroker\\n物理网关\] class B active  
    EB(((⚡ EventBus\\n异步内存总线))) class EB core

    subgraph 🧠 极速决策域 (L1 Memory Cache)  
        A\[AIAgentStrategy\\n策略大脑\] class A memory  
        M\[MemoryPortfolio\\n极速内存账本\] class M memory  
    end

    subgraph 💾 旁路归档域 (L2 Persistent Storage)  
        D\[DataRecorder\\n数据刻录机\] class D storage  
        DB\[(SQLite / Redis\\n物理数据库)\] class DB storage  
    end

    %% \================= 流转逻辑 \=================  
    B \== 1\. 物理成交抛出 FillEvent \==\> EB  
      
    EB \== 2a. 纳秒级派发 (主干线) \==\> A  
    A \-. 更新内部 self.positions .-\> A  
      
    EB \== 2b. 纳秒级派发 (主干线) \==\> M  
    M \-. 更新全域 self.account\_data .-\> M  
      
    EB \-. 2c. 毫秒级异步派发 (旁路) .-\> D  
    D \-. 3\. 异步写入/UPSERT .-\> DB
```

## **🧠 三、 本地影子状态机 (Local Shadow State)**

在当前的架构中，我们彻底抛弃了全局共享内存变量（如 self.context.global\_position\_cache）。

* **物理映射**：src/plugins/strategies/ai\_agent\_strategy.py、src/plugins/portfolio/mem\_portfolio.py  
* **运作机制**：  
  * 每个业务插件内部维护自己的 self.positions 字典，这便是它的**影子状态机**。  
  * 它不需要去外部系统“拉取 (Pull)”缓存，而是通过**倾听 (Listen)** 事件（FillEvent, PositionSyncEvent）来**被动维持**这个缓存的鲜活性。  
* **生动比喻**：就像战场上，狙击手（Agent）不需要每次开枪前打电话问后勤部（Database）自己还有几发子弹。后勤部发配弹药时会通过无线电（EventBus）广播，狙击手自己在脑子里（Local Cache）记着即可。

## **🚀 四、 终极远景：分布式微服务演进 (Distributed Scalability)**

“事件溯源 \+ 本地状态机”的架构，不仅解决了单机并发性能问题，更为未来“无痛演进微服务”打下了最坚实的物理基础。

目前，核心业务逻辑已经完全做到了 **环境无关 (Environment Agnostic)**。

### **沙盘推演：从单机到跨国集群**

假设资金体量从 100 万做到 1000 万，单台服务器的 CPU 无法支撑海量 Tick 数据与多个大模型的并发请求。我们将系统物理拆分：

* **服务器 A (香港机房)**：仅运行 FutuBroker 负责极速连接交易所，降低物理延迟。  
* **服务器 B (美国机房)**：仅运行 AIAgentStrategy 负责与 DeepSeek/OpenAI 进行低延迟的内网 API 通信。  
* **服务器 C (云端 RDS)**：运行数据库与 DataRecorder。

**在当前的架构下，我们需要改动什么代码？**

* src/plugins/strategies/ai\_agent\_strategy.py：**0 修改！**  
* src/plugins/brokers/futu\_broker.py：**0 修改！**  
* **唯一改动点**：只需将 src/core/event\_bus.py，从现在的 Python 本地 asyncio.Queue，替换成基于 Kafka 或 Redis Pub/Sub 的网络消息队列驱动。

这就是 **事件溯源 (Event Sourcing)** 的终极威力：业务组件只关心自己收到了什么事件，完全不关心事件是跨越了内存在同一个进程里传递的，还是跨越了太平洋通过海底光缆传递过来的。

## **📜 五、 架构开发纪律 (Architecture Guidelines)**

未来的任何协同开发与代码演进，必须严守以下三条底线：

1. **流与状态分离 (Stream vs State)**：事件是绝对流动的，状态是高度局部的。  
2. **单一事实来源 (Single Source of Truth)**：内存中的局部状态机只能通过 EventBus 推送的标准事件来变更，绝不允许跨组件直接调用对象属性进行篡改。  
3. **旁路持久化 (Bypass Persistence)**：数据库默默在角落里监听一切，记录一切，但永远不准介入实时的高频决策链路！