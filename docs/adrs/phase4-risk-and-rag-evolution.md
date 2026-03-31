# 🗺️ Quant Empire - Phase 4 开发蓝图 (资金风控与 RAG 神经进化)

## 【执行摘要】

在完成了底层的物理网关 (`Futu`/`Finnhub`)、高频清算引擎 (`SettlementEngine`) 以及基于 `Tool-Calling` 的多智能体合议系统 (`Agentic Network`) 后，系统已经具备了强悍的“感知”与“决策”能力。

接下来的 Phase 4 开发，我们将打通交易链路的最后两公里：**“如何科学地下注 (Sizing & Risk)”** 以及 **“如何从盈亏中进化 (RAG Reflection)”**。

```mermaid
graph TD
    subgraph "核心模块一: 智能仓位与风控"
        A(AIDecisionEvent) --> B[KellySizer];
        B -- 计算股数 --> C(OrderRequestEvent);
        C --> D[RiskPipeline];
        D -- 硬风控拦截 --> E(Finalized Order);
    end

    subgraph "核心模块二: RAG 神经进化"
        F[SettlementEngine] -- 产生PnL --> G(ai_decision_memory DB);
        H(EODSyncCompletedEvent) --> I[PostMarketReflectorAgent];
        I -- 扫描 --> G;
        I -- 生成教训 --> J[Vector DB (ChromaDB)];
        K[FeatureEngine] -- 交易前检索 --> J;
        K -- 附带记忆 --> L(Feed to AI Agent);
    end

    subgraph "核心模块三: 可视化指挥舱"
        M[Dashboard] -- 读取 --> G;
        M -- 读取 --> N(account_history DB);
        M -- 读取 --> O(Live Agent Logs);
    end

    E --> F;
```

## 🎯 核心模块一：智能仓位与风控管线 (Portfolio & Risk Management)

**【痛点背景】** 目前 AI 首席投资官 (CIO) 仅输出方向 (`BUY`/`SELL`) 和置信度 (`Confidence`)。我们需要一个强逻辑的数学模块，将 AI 的“意图”转化为精确的“股数”，并在下发到底层算法引擎前进行致命风险拦截。

### 🛠️ Task 1.1: 凯利头寸分配引擎 (`KellySizer`)

**核心职责**: 基于胜率赔率模型与资金池现状，动态计算绝对交易股数。

*   **📥 输入 (`Subscribe`)**: 监听事件总线的 `AIDecisionEvent`。  
*   **📤 输出 (`Publish`)**: 生成携带精确 `quantity` 的 `OrderRequestEvent`。  
*   **🧠 核心算法**:  
    *   **分数凯利 (`Fractional Kelly`)**: 利用 CIO 输出的 `confidence` 作为胜率代理，结合底层查到的 `price` 与目标波动率，计算仓位占比（通常使用 Quarter-Kelly 或 Half-Kelly 防止满仓爆仓）。  
    *   **资金对齐**: 调用 `DatabaseManager` 获取账户最新的 `buying_power` 进行购买力约束。

### 🛠️ Task 1.2: 全局风控审查管线 (`RiskPipeline`)

**核心职责**: 在订单流向 `AlgoExecutionEngine` (TWAP 冰山引擎) 前的最后一道硬拦截闸门。

*   **📥 输入 (`Subscribe`)**: 拦截 `OrderRequestEvent`。  
*   **🛡️ 审查矩阵**:  
    *   **单票敞口上限 (`Max Position Exposure`)**: 阻断超过总资金特定比例（如 20%）的加仓行为。  
    *   **融券弹药库审查 (`Short Pool Check`)**: 做空前强制校验 `stock_margin_rates` 表的 `short_pool_remain` 是否充足。  
    *   **防洗盘熔断 (`Wash Trade Prevention`)**: 针对同一标的在短时间（如 1 小时）内频繁的反向交易指令进行冷却拦截。

## 🧠 核心模块二：RAG 神经复盘与自我进化 (Reflection & Evolution)

**【痛点背景】** `SettlementEngine` 已经实现了完美的 `FIFO` 撮合，并将每笔交易的真实盈亏 (`PnL%`) 写回了 `ai_decision_memory` 数据库。但当前系统处于“失忆”状态，未能利用这些血泪教训。

### 🛠️ Task 2.1: 盘后冥想引擎 (`PostMarketReflectorAgent`)

**核心职责**: 利用大模型对当日交易进行深度归因分析。

*   **⏳ 触发时机**: 每日收到 `EODSyncCompletedEvent` (盘末对账完成) 后触发。  
*   **🔄 执行逻辑**:  
    1.  扫描数据库，提取今日所有带有绝对 `PnL%` 的闭环交易记忆。  
    2.  组装 Prompt 给大模型（例如：“你买入 NVDA 亏损了 5%，当时你因为利好新闻买入，但忽略了 `RSI_14=80` 的超买警告。请总结教训”）。  
    3.  **成果产出**: 生成一段高度浓缩的经验法则 (`Lesson Extracted`)。

### 🛠️ Task 2.2: 经验向量化与检索链路 (Vector DB Integration)

**核心职责**: 将经验转化为 AI 潜意识，在下次交易前提前唤醒。

*   **🗄️ 存储选型**: 引入轻量级向量库（推荐 `ChromaDB` 或 `SQLite-VSS`）。  
*   **🔗 检索闭环**:  
    *   修改 `FeatureEngine` 的数据组装逻辑。  
    *   在为 CIO 准备行情研报前，先将当前标的或市场特征 (`Feature`) 进行向量化。  
    *   通过余弦相似度检索出 Top-3 最相关的历史教训，作为 `WakeUp_Memory_Context` 强行塞入 CIO 的系统提示词中，实现“不二过”。

## 📊 核心模块三：可视化全息指挥舱 (Holographic Dashboard)

**【痛点背景】** 系统目前仅有底层的 CPU/RAM/API 延迟监控，急需面向交易员的业务逻辑监控大屏。

### 🛠️ Task 3.1: 交易业务仪表盘 (`trading_dashboard.py`)

**核心职责**: 使用 `Streamlit` 或 `Dash` 构建直观的系统运转界面。

*   **📈 实时资金曲线 (`Equity Curve`)**: 基于 `account_history` 绘制带有回撤 (`Drawdown`) 指标的 `TWRR` 收益率图表。  
*   **📡 探员脑电波 (`Agent Brainwaves`)**: 实时滚动展示黑天鹅、趋势、叙事探员的推理日志与 CIO 的决议流。  
*   **🧊 冰山监控 (`Iceberg Tracker`)**: 可视化展示 `AlgoExecutionEngine` 当前切片的 `TWAP` 订单进度条。  
*   **🛠️ 武器库统计 (`Tool Analytics`)**: 统计分析各原子工具（如期权链探测、暗池扫描）的调用频次及其带来的胜率贡献。

## 📅 执行路径与里程碑 (Milestones)

为了保证系统迭代的稳定性，建议严格按以下顺序推进落地：

1.  👉 **Milestone 1: 肌肉的闭环 (`KellySizer` & `RiskPipeline`)**  
    *   *完成标志*: 系统能够接收 AI 信号，并精准计算出下单股数，同时风控管线能成功拦截非法（超额/缺货）订单，并顺利交由 `TWAP` 引擎执行。  
2.  👉 **Milestone 2: 灵魂的觉醒 (`PostMarketReflector` & RAG Integration)**  
    *   *完成标志*: 在第二天的模拟盘日志中，能观察到 CIO 的 `Prompt` 中成功嵌入了前一天的亏损教训，并据此改变了交易决策（如放弃追高）。  
3.  👉 **Milestone 3: 视界的展开 (Holographic Dashboard)**  
    *   *完成标志*: 可在浏览器中实时查阅系统的盈亏曲线与 AI 推理流，满足生产级别的运维监控需求。
