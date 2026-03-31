# 🗺️ Quant Empire - Phase 5 开发蓝图 (跨市场套利与自我进化网络)

## 【执行摘要】

在 Phase 4 中，我们赋予了系统物理风控的“肌肉”和 `RAG` 反思的“潜意识记忆”。系统目前能够稳定地运行在港美股市场，并提供全息的数据监控。

然而，经过极端的实盘压力测试（如地缘政治冲突引发的单边暴跌），系统暴露出静态权重分配、宏观感知盲区以及微观盘口透视不足等问题。

接下来的 Phase 5 开发，我们将主攻 **“强化学习优胜劣汰”**、**“7x24小时跨域套利”** 与 **“L2 微观结构对抗”**，让系统彻底具备自我进化的生命力与机构级的防弹装甲。

## 🏗️ 全局架构蓝图 (Global Architecture Blueprint)

为了支撑 Phase 5 的复杂业务，系统架构将在四个核心维度进行升维：

```mermaid
graph TD
    subgraph "💡 感知层扩维"
        A[Crypto Gateway (CCXT)] --> B(7x24h Tick Stream);
        C[Macro Radar] -- VIX & Oil --> D(全频段共振探测);
    end
    
    subgraph "💡 决策层闭环 (RL)"
        E[Trade Ledger] --> F[AgentPerformanceTracker];
        F -- Agent Scores --> G[DynamicWeightController];
        G -- Updated Weights --> H[AIAgentStrategy];
    end

    subgraph "💡 微观执行降维 (L2)"
        I[Order] --> J[Smart Order Router];
        J -- Maker/Taker --> K(券商);
        L[L2 Order Book] --> M[HK Broker Queue Tracker];
        M --> J;
    end

    subgraph "💡 全域风控底线"
        N[Portfolio] --> O(50% 总敞口熔断);
    end
```

*   **感知层扩维**: 引入全天候流数据引擎。通过 `CCXT` 接入币安等 Crypto 网关；同时升级宏观雷达，纳入 `VIX`（恐慌指数）与原油（地缘政治指标），实现全频段共振探测。
*   **决策层闭环 (RL Loop)**: 构建基于 `PnL` 的反馈神经回路。链路为：`Trade Ledger` (真实交割单) ➔ `AgentPerformanceTracker` (纪委算分) ➔ `DynamicWeightController` (权重重分配) ➔ `AIAgentStrategy` (CIO合议庭)。彻底消灭硬编码权重。
*   **微观执行降维 (L2 Game)**: 引入 `Smart Order Router (SOR)` 与 `HK Broker Queue` 席位追踪。从盲目的市价吃单 (`Taker`)，进化为洞悉主力身份、主动挂单 (`Maker`) 的微观掠食者。
*   **全域风控底线**: 建立 50% 资产敞口大盘物理熔断机制，防范 AI 在黑天鹅事件中的“抄底耗尽”风险。

## 🧬 核心模块一：智能体强化学习与达尔文机制 (Agent Darwinism & RL)

**【痛点背景】** 目前幕僚长收集探员意见时，权重是静态初始化的。我们需要引入强化学习 (`RL`) 的反馈机制，让探员的话语权随其历史预测的“准确率”进行动态浮动。

### 🛠️ Task 1.1: 探员战绩独立审计与奖励函数 (`AgentPerformanceTracker`)

*   **核心职责**: 充当系统的“纪委”。在 `SettlementEngine` 算出真实盈亏后，提取历史 `agent_votes`，执行奖励函数 (`Reward Function`)。  
*   **🧮 奖励函数设计 (`Reward Matrix`)**:  
    *   **盈利局 (`PnL` > 0)**: 看对 `+1.0`，观望 `-0.2` (错失惩罚)，看错 `-1.0`。  
    *   **亏损局 (`PnL` < 0)**: 逆势看对(真理少数派) `+1.0`，观望 `+0.5` (避险奖励)，看错 `-1.5` (血亏严惩)。

### 🛠️ Task 1.2: 动态权重自适应机制 (`DynamicWeightController`)

*   **核心职责**: 通过指数移动平均 (`EMA`) 每日重置并微调探员的基础权重 `W_agent`。  
*   **🧮 EMA 权重更新公式**: `W_new = W_old * (1 - alpha) + Score * alpha`
*   **❄️ 冰点休眠熔断**: 当探员权重衰减至 `< 0.1` 时，触发【降级休眠】，在接下来的 5 个交易日内强行关禁闭，节省 API 算力。

## 🌍 核心模块二：7x24 跨资产猎场与 Crypto 熔断机制

**【痛点背景】** 传统金融市场的休市带来了巨大的流动性断层。我们将接入加密资产网关，实现日不落跨域套利，同时引入衍生品独有的风控约束。

### 🛠️ Task 2.1: Crypto 物理网关与衍生品风控 (`CryptoMarketProvider` & `CCXTBroker`)

*   **核心职责**: 接入 `BTC/ETH` 等核心数字资产永续合约 (`Perpetual Futures`) 的实时 Tick 与下单。  
*   **🛡️ 加密专属风控防线**:  
    *   **资金费率绞肉机 (`Funding Rate`)**: 若做多费率 `> 0.1%`，硬性阻断建仓，防范缓慢吸血。  
    *   **强平雷达 (`Liquidation Distance`)**: 若现价距离爆仓价不足 8%，强制接管系统执行市价全平 (`Market Close All`)。

### 🛠️ Task 2.2: 跨市场联动套利策略 (`CrossMarketArbitrageStrategy`)

*   **核心逻辑**: 捕捉 TradFi 与 Crypto 之间的 Lead-Lag 效应。若周末 Crypto 大盘连续净流入，周一美股盘前自动生成看多 `MSTR` 或 `COIN` 的高置信度预触发信号。

## 🧊 核心模块三：微观订单簿对抗与智能路由 (L2 Micro-Game & SOR)

**【痛点背景】** 仅凭 K 线与成交量，极易被主力的“对倒洗盘”与“假突破”诱骗。必须深入 L2 十档盘口。

### 🛠️ Task 3.1: 智能订单路由引擎 (`SmartOrderRouter`)

*   **核心职责**: 化 `Taker` 为 `Maker`，主动提供流动性赚取返佣，压缩滑点摩擦。  
*   **⚙️ SOR 状态机 (`State Machine`)**:  
    1.  探测盘口 ➔ 潜伏挂单 (`Maker` 买一) ➔ 15秒倒计时 ➔ 超时追价 (转 `Taker` 市价扫盘)。

### 🛠️ Task 3.2: 港股主力席位追踪 (`HKBrokerTrackingTool`)

*   **核心职责**: 通过富途 API 获取十档盘口背后的经纪牌号 (`Broker ID`)。  
*   **战术判定**: 区分外资投行、南下资金（Smart Money）与散户券商（Dumb Money）。识破虚假放量，寻找真实的机构吸筹/派发安全垫。

## ☢️ 核心模块四：系统级核弹防御防线 (Systemic Risk Shield)

**【痛点背景】** 在极端地缘政治冲突下，局部技术面会完全失效，导致机器疯狂“接飞刀”耗尽可用资金。

### 🛠️ Task 4.1: 宏观雷达盲区修复 (Macro Resonance Upgrade)

*   **新增因子**: 在宏观雷达中强制引入 **原油 (`CL=F`)** 与 **恐慌指数 (`^VIX`)**。  
*   **熔断动作**: 一旦 `VIX` 单日涨幅超 20% 或原油暴涨 5%，强制宏观探员投出 `<VETO_EXECUTED>` 一票否决，全域锁死抄底动作。

### 🛠️ Task 4.2: 大盘总仓位刹车 (Portfolio Kill-Switch)

*   **核心防线**: 在 `RiskPipeline` 的预授权资金锁中，新增 `daily_buy_exposure` 状态机。  
*   **熔断动作**: 单日累计开仓耗用资金一旦突破总资产的 50%，系统直接物理拒单，防范单边暴跌市中的并发满仓陷阱。

## 📦 技术栈与物理目录映射 (Dependencies & Structure)

*   **增补依赖**: `ccxt>=4.2.0`, `websockets>=12.0`
*   **目录落点**:
    ```
    src/
    ├── core/
    │   └── clients/
    │       └── ccxt_client.py               # 🌟 [Task 2.1] 统一数字资产网关单例
    ├── plugins/
    │   ├── providers/market/
    │   │   └── crypto_market_provider.py    # 🌟 [Task 2.1] 24/7 Tick 行情推流泵
    │   ├── brokers/
    │   │   └── ccxt_broker.py               # 🌟 [Task 2.1] 币安/OKX 下单路由网关
    │   ├── portfolio/
    │   │   └── agent_performance_tracker.py # 🌟 [Task 1.1] 探员战绩与胜率结算纪委
    │   ├── strategies/components/
    │   │   └── dynamic_weight_controller.py # 🌟 [Task 1.2] 强化学习权重自适应器
    │   ├── tools/
    │   │   ├── macro_tools.py               # 🔄 [Task 4.1] 升级 VIX/原油核弹预警
    │   │   └── smart_money_tools.py         # 🌟 [Task 3.2] 新增港股经纪牌跟踪
    │   └── execution/
    │       ├── risk_pipeline.py             # 🔄 [Task 4.2] 新增预授权资金锁与 50% 刹车
    │       └── smart_order_router.py        # 🌟 [Task 3.1] 智能订单发单/撤单状态机 (SOR)
    ```

## 📅 执行路径与攻坚里程碑 (Milestones)

📌 **Milestone 1: 终极风控与权利交接 (Task 1.1, 1.2, 4.1, 4.2)**
*   *目标*: 先夯实防线，再放权给机器。实装大盘 50% 刹车、VIX 核弹预警，并上线动态权重纪委。  
*   *完工标志*: 探员每日根据 `PnL` 被自动打分，权重浮动记录在案。

📌 **Milestone 2: 微观降维打击 (Task 3.1, 3.2)**
*   *目标*: 实装 `SOR` 路由引擎与 `HK Broker` 席位追踪。  
*   *完工标志*: 彻底告别被动吃单；探员能够在日志中准确报告“盘口买一惊现高盛吸筹”。

📌 **Milestone 3: 航向深海 (Task 2.1, 2.2)**
*   *目标*: 接入 Crypto 测试网，打通 7x24 小时的数据与交易双向链路。  
*   *完工标志*: 周末非交易时段，系统能正常接收 `BTC` 行情并生成实盘订单。

🚨 **【最终愿景】**: 将 Quant Empire 打造为一个不仅能从海量数据中推理，更能从真实资金痛觉中自我进化的顶级掠食者。
