# 🌌 Quant Empire - V7.0 全局架构演进与优化白皮书

## 核心架构哲学 (Core Philosophy)
本系统采用 **事件驱动 (`Event-Driven`)** 结合 **五阶数据流水线 (`5-Stage Pipeline`)** 的微服务架构。

**核心理念**: 数据是流动的河水，规则是河道上的滤网；AI 负责极致的 Alpha 挖掘，系统底层负责绝对的 Beta 兜底。

## 五阶数据流水线设计 (The 5-Stage Pipeline)

```mermaid
graph TD
    subgraph "🌊 感知层 (Ingestion)"
        A(Raw Market Data) --> B[MarketDataGateway];
        B --> C{BadTickFilter};
        C --> D{NewsDeduplicationFilter};
        D --> E(Cleaned Data Stream);
    end

    subgraph "🧠 认知层 (Pre-Inference)"
        E --> F[AIAgentStrategy];
        F --> G{VolatilityWakeupRule};
        G --> H{PenaltyBoxRule};
        H -- 过滤 --> I(唤醒 AI 决策);
    end

    subgraph "⚖️ 裁决层 (Compliance)"
        I --> J[ComplianceRuleEngine];
        J --> K{LongOnlyRule};
        K --> L{MacroVetoRule};
        L --> M{TrendAlignmentRule};
        M -- 审查 --> N(交易意图 Signal);
    end

    subgraph "🛡️ 防御层 (Risk & Defense)"
        N --> O[DynamicRiskManager];
        O --> P{TrailingATRStop};
        P --> Q{BreakEven};
        Q --> R{TimeDecay};
        R -- 监控 --> S(持仓风险状态);
    end
    
    subgraph "🔪 执行层 (Execution)"
        S --> T[AlgoExecutionEngine];
        T --> U{TwapSlicer};
        U --> V{SlippageControl};
        V -- 执行 --> W(券商接口);
    end
```

### 🌊 1. 感知层：数据清洗管线 (Ingestion Pipeline)
*   **职责**: 过滤脏数据、统一时间戳、去重。
*   **核心组件**: `MarketDataGateway`
*   **挂载拦截器**:
    *   `BadTickFilter`: 剔除极端跳空或价格为 0 的脏 Tick。
    *   `NewsDeduplicationFilter`: 基于哈希算法的 12 小时新闻物理防重。

### 🧠 2. 认知层：AI 唤醒拦截管线 (Pre-Inference Pipeline)
*   **职责**: 保护算力，防止大模型在垃圾行情中被频繁唤醒。
*   **核心组件**: `AIAgentStrategy` (入口端)
*   **挂载拦截器**:
    *   `VolatilityWakeupRule`: 死水震荡静默拦截。
    *   `PenaltyBoxRule`: 防锯齿小黑屋冷却拦截。

### ⚖️ 3. 裁决层：合规与风控管线 (Compliance Pipeline)
*   **职责**: 最高法院，审查 AI 大脑输出的交易意图是否合法。
*   **核心组件**: `ComplianceRuleEngine` (独立组件)
*   **挂载拦截器**:
    *   `LongOnlyRule`: 零底仓禁止裸卖空物理拦截。
    *   `MacroVetoRule`: 宏观 3-Sigma 危机一票否决。
    *   `TrendAlignmentRule`: 均线右侧确认拦截 (防止左侧接飞刀)。

### 🛡️ 4. 防御层：动态持仓追踪管线 (Risk & Defense Pipeline)
*   **职责**: AI 买入后接管订单，进行无情的物理级砍仓和锁润。
*   **核心组件**: `DynamicRiskManager`
*   **执行法则**:
    *   `TrailingATRStop`: 单向棘轮 ATR 追踪止损。
    *   `BreakEven`: 1R 阶梯保本锁定。
    *   `TimeDecay`: 超时无效持仓耗散平仓。

### 🔪 5. 执行层：微观结构管线 (Execution Pipeline)
*   **职责**: 隐藏交易意图，消除微观滑点摩擦。
*   **核心组件**: `AlgoExecutionEngine`
*   **挂载拦截器**:
    *   `TwapSlicer`: 冰山碎单切割器。
    *   `SlippageControl`: 异常点差熔断器。

## V7.0 深度架构优化路线图 (Roadmap)

#### Phase 1: 规则引擎独立化与并发改造 (DAG Engine)
*   **动作**: 将散落在策略中的 `rules` 彻底剥离，建立独立的 `ComplianceRuleEngine`。
*   **目标**: 引入 `asyncio.gather` 实现规则并发校验，提升高频 Tick 处理速度，做到极速 Fail-Fast。

#### Phase 2: 状态机持久化与容灾恢复 (Event Sourcing)
*   **动作**: 消除内存中的持久化 `Dict`（如惩罚箱倒计时、追踪止损最高价）。
*   **目标**: 所有状态变更写入 `SQLite` (WAL 模式)。系统重启时，通过回放日志秒级重建风控上下文，彻底消除断电导致的“孤儿持仓”。

#### Phase 3: 全局资金调度器引入 (Portfolio Allocator)
*   **动作**: 在【裁决层】后方加入中央调度中枢。
*   **目标**: 解决多资产并发信号的资金争夺问题。利用凯利公式 (`Kelly Criterion`) 和动态协方差，实现机构级的动态仓位分配。

#### Phase 4: 自我进化闭环 (The Ouroboros Loop)
*   **动作**: 将 `SettlementEngine` 的真实盈亏数据，无缝喂给 `RAGReflectionEngine`。
*   **目标**: 系统不仅能回放失败的交易，还能自动调整特定 Agent 的决策权重 (`Dynamic Weight`)，实现真正的强化学习与逻辑自愈。
