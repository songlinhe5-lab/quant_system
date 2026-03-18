# 🧠 量化交易系统核心架构解析与代码映射
本文档旨在阐述本量化交易系统（V1.0）的四大核心架构理念，并详细说明这些理念在当前代码库中的具体落地位置与实现方式。本系统采用高度解耦的现代异步架构设计，确保了系统的高可用性与极强的扩展能力。

## 1. EventBus (事件总线)
💡 架构概念
事件总线是系统的“中枢神经”。在总线架构下，各个业务模块（插件）之间“互不相识”，它们仅通过向总线**发布（Publish）或订阅（Subscribe）**特定格式的“事件（Event）”来进行数据交流。这种设计实现了系统模块间的彻底异步与绝对解耦。

### 💻 代码映射

#### 核心引擎 (src/core/event_bus.py)：

包含 EventBus 类。

核心动作：publish()（广播事件）和 subscribe()（监听事件）。

底层机制：使用 asyncio.Queue 作为高并发的数据缓冲池。

#### 契约载体 (src/core/models.py)：

总线上流转的“标准数据包”，全部基于严格的 Pydantic 模型定义。

核心事件流：TickEvent（行情切片） -> SignalEvent（AI 决策信号） -> OrderEvent（发向券商的订单） -> FillEvent（券商返回的成交回报）。

## 2. Microkernel (微内核挂载)
💡 架构概念
微内核架构（又称“插件化架构”）主张将系统分为两部分：极其轻量级的“核心（Kernel）”与负责所有具体业务逻辑的“外设插件（Plugins）”。数据源、交易策略、风控防火墙、券商通道等均作为独立插件，可通过配置文件动态插拔，无需硬编码。

### 💻 代码映射

#### 注册表与加载器 (src/core/registry.py)：

包含 PluginRegistry 类。

核心机制：在系统启动时，利用 Python 反射机制（importlib.import_module）根据配置动态加载并实例化插件类。

#### 中央配置文件 (config.yaml)：

系统的控制中心。通过定义 active_plugins 数组，一键切换系统运行模式（如：将 CSVProvider 切换为实盘爬虫，或将 SimBroker 切换为实盘网关）。

#### 系统上下文 (src/core/context.py)：

包含 SystemContext 类。它是被微内核注入到每个实例化插件里的环境句柄，提供全局级别的配置与对象访问能力。

## 3. FeatureEngine (特征状态机)
💡 架构概念
行情数据（Raw Tick）是瞬息万变且无状态的。特征状态机的作用是通过建立“滑动窗口（Sliding Window）”，将流水的底层数据沉淀为系统的“记忆”，并实时提炼出 AI 大模型或传统算法能够理解的“高维时序特征”（如均线、动量、波动率等）。

### 💻 代码映射

#### 状态机本体 (src/plugins/strategies/feature_engine.py)：

包含 FeatureEngine 类。

核心状态：内部维护 _price_history 和 _volume_history 变量。

底层机制：采用高性能的 collections.deque(maxlen=N)。当新数据流入时，自动挤出旧数据，维持一个永远是最新的滚动记忆体。

#### 因子计算器 (src/plugins/strategies/factor_lib.py)：

包含纯数学运算的静态方法。从 deque 提取序列后，负责计算 SMA（简单移动平均）、Momentum（动量）和 Volatility（波动率）等指标，最终组装成标准 JSON 投喂给策略大脑。

## 4. Shadow Ledger (影子账本风控)
💡 架构概念
在分布式或高频系统中，风控引擎如果在每次发单前都去跨组件查询主数据库或主资金账本，会导致严重的“强耦合”与性能瓶颈。影子账本（Shadow Ledger）模式下，风控引擎在自身内部独立监听总线上的“写事件”，复刻并维护一个轻量级的、属于自己的只读账本副本，实现旁路风控。

### 💻 代码映射

#### 独立防线 (src/plugins/risk/simple_risk.py)：

包含 SimpleRisk 类。

隔离体现：该模块中没有任何跨组件强耦合代码（如 import MemoryPortfolio）。

#### 影子状态维护：

通过 self.event_bus.subscribe(FillEvent, self.on_fill) 自主监听全系统的成交回报。

在内存中实时维护 self.shadow_positions（影子持仓）和 self.shadow_cash（影子资金），以此为依据进行极速的“裸卖空”及“爆仓”拦截。即使主账本模块宕机，风控防线依然坚不可摧。