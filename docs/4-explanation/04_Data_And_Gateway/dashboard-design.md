# **🌌 Quant Empire \- 全息指挥室 (Dashboard) 架构设计白皮书**

Dashboard 是 Quant Empire 的“上帝视角”观测塔与最终的战报输出终端。本系统专为极客量化交易员设计，提供实时的资产 KPI、决策意识流和双语情报监控。

## **🎯 一、 需求背景与核心哲学 (The Why)**

### **1\. 痛点分析**

在传统的量化系统中，前端 UI 往往与底层交易引擎深度耦合。如果前端因为拉取大量历史图表而卡顿，甚至发生 OOM，会直接拖垮底层的交易主循环，导致灾难性的后果。此外，AI 交易员的推理过程如果只保留在控制台日志中，极难进行盘后复盘。

### **2\. 核心设计哲学**

* **读写绝对分离 (CQRS Pattern)**：Dashboard **绝不**直接干预交易引擎的运行，也**不**直接读取内存中的状态机。  
* **数据库作为总线 (DB as a Bus)**：Dashboard 通过只读（Read-Only）模式实时映射 SQLite 数据库中的时序数据。即使前端 UI 彻底崩溃，底层的量化交易引擎也能毫无感知地继续物理交割。

## **⚙️ 二、 架构拓扑与数据流转 (Architecture)**

Dashboard 采用了被动的“拉取 (Pull)”模式，依靠 Streamlit 的高效缓存机制进行准实时的数据切片与渲染。

```mermaid
graph TD  
    subgraph 🛡️ 底层量化交易引擎 (Core Backend)  
        A[AIAgentStrategy] -->|抛出决策事件| B((EventBus))  
        C[MemoryPortfolio] -->|抛出资金快照| B  
        B -->|旁路异步落盘| D[DataRecorder]  
        D -->|INSERT/UPSERT| DB[(SQLite: quant_system.db)]  
    end

    subgraph 🌌 全息指挥室前端 (Dashboard UI)  
        DB -.->|@st.cache_data 准实时轮询| E[数据清洗与加载引擎]  
        E --> F[💰 资产指标卡 & 净值曲线 HUD]  
        E --> G[🧠 潜意识矩阵 & 决策流]  
        E --> H[📰 全域双语情报流]  
    end
```

## **🔗 三、 核心模块与物理映射 (Core Components)**

本文档中的逻辑严格对应工程中的以下物理文件：

* **前端渲染引擎**: `dashboard/app.py` 
  * **职责**: 承担所有 UI 绘图、SQL 查询与指标计算展示。  
* **底层数据刻录机**: `src/plugins/portfolio/data_recorder.py`  
  * **职责**: 负责将 `account_history` 和 `ai_decision_memory` 异步落盘，为大屏供弹。  
* **AI 策略大脑**: `src/plugins/strategies/ai_agent_strategy.py`  
  * **职责**: 产生潜意识矩阵所需的 `confidence` (置信度) 与 `reasoning` (思维链)。

### **数据源精准映射 (Data Lineage)**

| 前端渲染模块 | 数据源表 (SQLite) | 对应底层架构组件 | 刷新频率 |
| :---- | :---- | :---- | :---- |
| **资产指标卡 (HUD)** | `account_history` | `MemoryPortfolio` | 每 60 秒 (或跟随 Tick) |
| **资金净值轨迹图** | `account_history` | `MemoryPortfolio` | 实时拉取最新 500+ 条 |
| **右侧最新指令流** | `ai_decision_memory` | `AIAgentStrategy` | 仅捕获 `BUY` / `SELL` |
| **底部 AI 思维矩阵** | `ai_decision_memory` | `AIAgentStrategy` | 实时心跳 (包含 `HOLD`) |

## **📊 四、 核心指标与计算引擎 (Metrics & Computation)**

### **1\. 资产指标卡 (Top Metrics)**

* **帝国总资产 (Total Equity)**：直接读取 `account_history` 表最新一条的 `total_assets`。对于港股市场，单位锁定为 HK$。  
* **日内盈亏 (Daily PnL)**：当前总资产 - 本日第一笔快照总资产。用于快速评估当日策略表现。  
* **系统最大回撤 (Max DD)**：全局时间序列内的峰值回落百分比。  
  * *计算公式*：min((当前资产 - 历史最高资产) / 历史最高资产) * 100%。

### **2\. 高精度资金轨迹图 (Equity Curve)**

* **Y轴极微距缩放**：Y 轴起点**不固定为 0**，而是动态锁定为 `[当前周期最低资产 * 0.999, 最高资产 * 1.001]`，清晰呈现微小资金异动。  
* **信号精准叠加 (Signal Markers)**：通过 Pandas 的 `merge_asof` 函数，将 AI 的 `BUY`/`SELL` 时间戳进行“向后最近邻对齐”，从而将红绿买卖标记精准锚定在资金曲线上。

### **3\. 潜意识矩阵 (Decision Matrix)**

* **置信度条 (Confidence Bar)**：提取大模型结构化输出中的 `Confidence` 字段，以进度条形式直观展现。  
* **反思池 (Lesson Extracted)**：展示 `backfill_reflections.py` 脚本隔夜盘后总结的错题本数据，完成交易逻辑的闭环。

## **🚀 五、 扩展与开发规范 (Extensibility SOP)**

如果未来需要向大屏中添加新的分析图表（例如：板块热力图、期权异动分布），请严格遵循以下扩展纪律：

1. **绝对禁止前端直连 API**：  
   * Dashboard **绝不能**自己发起对 Finnhub/Futu 的网络请求！所有的行情、新闻数据必须由后端的 `MarketDataGateway` 获取并交由 `DataRecorder` 落盘 SQLite。前端只允许执行 `SELECT` 语句。  
2. **遵守 Streamlit 缓存机制**：  
   * 所有新增的数据拉取函数必须打上 `@st.cache_data(ttl=X)` 装饰器，防止前端每次重绘页面时疯狂施压数据库，导致 `Database Lock`。  
3. **UI 视觉纪律**：  
   * **背景色调**：深空黑 (`#1A1B26`)，遵循暗黑极客风。  
   * **买入/做多/安全**：极客绿 (`#00FF7F` 或 `#10B981`)  
   * **卖出/做空/警告**：警报红 (`#F7768E` 或 `#EF4444`)
