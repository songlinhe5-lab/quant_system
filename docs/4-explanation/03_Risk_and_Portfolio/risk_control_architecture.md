# 🛡️ 交易生命周期统一拦截矩阵 (V4.0)

## 核心痛点与破局思路

在先前的架构中，风控与校验逻辑散落在系统各处：

*   策略代码里硬编码了 `_is_market_open` 和 `cooldown` 的 `if-else` 校验。
*   风控引擎里维护了资金、碎股等物理拦截。

这种“散装”状态不仅难以维护，而且边界模糊，容易导致逻辑遗漏或重复校验。

**终极解法**: 建立一套统一的 `Rule Engine` (规则引擎) 协议，将其解耦并部署为贯穿交易生命周期的**三大拦截防线**。

---

## 三道防线 (The Three Lines of Defense)

通过这三道防线，我们将“逻辑校验”和“物理校验”完美分离，既保护了本金，又极大地节省了大模型的 API 调用成本。

```mermaid
graph TD
    subgraph "第一道防线：前置唤醒拦截"
        A(Tick Event) --> R1{Rules Check};
        R1 -- MarketTimeRule? --> R1_1;
        R1 -- MeetingCooldownRule? --> R1_1;
        R1_1{Pass?} -- No --> X1(Stop);
        R1_1 -- Yes --> B(唤醒 AI 大模型);
    end

    subgraph "第二道防线：意向信号拦截"
        B --> C(AI 生成决策);
        C --> R2{Rules Check};
        R2 -- SignalCooldownRule? --> R2_1;
        R2 -- MaxPositionRule? --> R2_1;
        R2_1{Pass?} -- No --> X2(Stop);
        R2_1 -- Yes --> D(广播 Signal Event);
    end

    subgraph "第三道防线：后置物理拦截"
        D --> E(凯利公式计算);
        E --> F(生成最终 Order);
        F --> R3{Rules Check};
        R3 -- CapitalSizingRule? --> R3_1;
        R3 -- NakedShortRule? --> R3_1;
        R3_1{Pass?} -- No --> X3(Stop);
        R3_1 -- Yes --> G(发送至券商);
    end

    style X1 fill:#ef4444,color:white
    style X2 fill:#ef4444,color:white
    style X3 fill:#ef4444,color:white
    style G fill:#22c55e,color:white
```

### 🛡️ 第一道防线：前置唤醒拦截 (Pre-Inference Filter)

*   **部署位置**: `AIAgentStrategy` (接收到 `Tick` 行情流时)
*   **核心职责**: 在唤醒昂贵的 AI 大模型之前进行早期拦截。
*   **适用规则示例**:
    *   `MarketTimeRule`: 当前是否在交易时段？(拒绝死水行情触发推理)
    *   `MeetingCooldownRule`: 距离上次召开 AI 内阁会议是否还在冷却期？(拒绝过度消耗 Token)
*   **拦截收益**: **零成本阻挡无效计算**。

### 🛡️ 第二道防线：意向信号拦截 (Pre-Signal Filter)

*   **部署位置**: `AIAgentStrategy` (AI 输出结论后，发送到 `EventBus` 之前)
*   **核心职责**: 在 AI 做出决策后，核对系统业务逻辑状态是否允许发射该意向信号。
*   **适用规则示例**:
    *   `SignalCooldownRule`: 同方向信号是否发送过于频繁？
    *   `MaxPositionRule`: AI 喊 `BUY`，但当前仓位已达系统上限？(阻断)
    *   `ZeroPositionRule`: AI 喊 `SELL`，但当前根本没有底仓？(阻断)
*   **拦截收益**: 防止无意义的信号在总线上造成拥堵，**化解 AI 的“持仓幻觉”**。

### 🛡️ 第三道防线：后置物理拦截 (Execution Risk Filter)

*   **部署位置**: `RiskPipeline` (接收到凯利公式计算完毕的最终订单时)
*   **核心职责**: 订单到达券商前的最后一道生死防线。基于真实的、绝对的内存账本进行物理核查。
*   **适用规则示例**:
    *   `CapitalSizingRule`: 账户里的真金白银还够不够？是否满足该市场的整手交易限制？
    *   `NakedShortRule`: 是否试图卖空未持有的股票（当无裸空权限时）？
*   **拦截收益**: **绝对的资金安全与合规保障**。

---

## 架构优势

1.  **代码极度纯净**
    策略主文件 (`ai_agent_strategy.py`) 中不再有任何繁杂的 `if-else` 时间判断和仓位计算，所有的验证过程全部浓缩为优雅的 `rule.evaluate(ctx)` 调用。

2.  **规则无限横向扩展**
    高度模块化的设计使得后续扩展极为容易。未来如果需要增加“波动率熔断规则”或“标的黑名单规则”，只需要在 `rules.py` 中编写一个继承标准接口的新类，然后像乐高积木一样注入到对应防线的配置数组中即可，对主体业务逻辑**零侵入**。
