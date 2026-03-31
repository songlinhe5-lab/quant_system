🗄️ Quant Empire 核心数据库架构白皮书 (v2.0)

版本: v2.0 (多账户/状态流分离架构)
设计目标: 彻底消除前端与底层的“账本撕裂”，支持机构级跨市场（港/美/A股）多资金账户的独立路由与结算，形成 AI 决策到订单执行的完美闭环。

一、 核心架构哲学

### 1.1. State (状态) 与 Stream (流) 的绝对隔离

v2.0 架构引入了现代高频交易系统最核心的设计模式：

-   **状态表 (State - 绝对真理池)**：
    -   **特点**: 永远只保留最新的一行数据，采用 `UPSERT`（存在则更新，不存在则插入）进行写入。
    -   **代表**: `broker_accounts`, `account_positions`。
    -   **用途**: 风控拦截、Dashboard 实时展示。
    -   **真理来源**: 券商 API 是唯一真理 (Single Source of Truth)。

-   **时序流表 (Stream - 历史记录仪)**：
    -   **特点**: Append-Only（只增不改），数据如流水般不断插入。
    -   **代表**: `account_history`, `trade_ledger`, `ai_decision_memory`。
    -   **用途**: 绘制收益曲线、盘后归因分析、AI 胜率复盘。

### 1.2. 双擎架构 (Dual-Engine): SQLite + VectorDB

为了同时满足结构化财务记账与非结构化 AI 语义理解的需求，我们采用双引擎架构：

-   **结构化账本引擎 (SQLite)**：负责精确的财务记账（强事务）。利用其 JSON 支持，存储 AI 的半结构化决策上下文。
-   **非结构化语义引擎 (VectorDB)**：负责存储 AI “盘后反思”的向量化表示 (Embeddings)，支持进行高效的 RAG（检索增强生成）。
-   **最终选型**: 采用 “**SQLite + 轻量级向量库扩展 (如 `sqlite-vec`)**”，在单一数据库文件内实现关系查询与向量检索的统一，极大降低系统复杂度。

---

二、 实体关系图 (ER Schema)
系统以 broker_accounts (资金账户) 为核心枢纽。每一个持仓、每一笔资金快照、每一笔交易流水，都必须严格挂载到某一个具体的 account_id 之下。

三、 数据字典 (Data Dictionary)
🏦 1. 资金账户状态表 (broker_accounts)
类型: State | 主键: account_id | 更新频率: 高 (随券商推送更新)
描述: 记录单个资金子账户的实时购买力、资产净值等核心指标。支持同一主账户下的港股融资、美股融券等多个子账户。

| 字段名 | 类型 | 说明 | 范例 |
| --- | --- | --- | --- |
| account_id | TEXT (PK) | 券商分配的资金账户唯一ID | "11223344_HK" |
| broker_name | TEXT | 券商通道名称 | "FUTU" |
| env | TEXT | 运行环境 | "REAL", "SIMULATE" |
| currency | TEXT | 基础结算货币 | "HKD", "USD" |
| total_assets | REAL | 实时总资产 (含持仓) | 1007661.57 |
| cash | REAL | 真实可用现金 | 980000.00 |
| buying_power | REAL | 最大购买力 (含两融杠杆额度) | 2000000.00 |
| frozen_cash | REAL | 被挂单锁定的资金 | 5000.00 |
| positions_val | REAL | 持仓标的总市值 | 27661.57 |
| unrealized_pl | REAL | 账户总维度未实现盈亏 | +150.00 |
| updated_at | DATETIME | 最后一次同步时间戳 | 2026-03-11 10:00:00 |

📦 2. 资金账户持仓快照表 (account_positions)
类型: State | 主键: (account_id, symbol) 联合主键 | 更新频率: 随成交或心跳更新
描述: 记录特定资金账户底下的实时持仓池。用于替换前端看板的“幻觉推导”。

| 字段名 | 类型 | 说明 | 范例 |
| --- | --- | --- | --- |
| account_id | TEXT | (FK)归属的资金账户ID | "11223344_HK" |
| symbol | TEXT | 标的代码 | "HK.00700" |
| qty | INTEGER | 真实持仓总数 | 200 |
| can_sell_qty | INTEGER | 实际可卖数量 (防 T+1 锁仓) | 100 |
| avg_cost | REAL | 摊薄建仓成本价 | 500.50 |
| market_val | REAL | 当前总市值 | 102000.00 |
| unrealized_pl | REAL | 单标的未实现盈亏 | +1000.00 |
| updated_at | DATETIME | 刷新时间 | 2026-03-11 10:05:00 |

📈 3. 账户时序快照表 (account_history)
类型: Stream | 主键: id | 更新频率: 低 (通常 5 分钟打点一次)
描述: 将 broker_accounts 的瞬时切片落盘保存，供前端绘制平滑的 NAV 资金图和计算最大回撤。

| 字段名 | 类型 | 说明 |
| --- | --- | --- |
| id | INTEGER (PK) | 自增序列 |
| account_id | TEXT (FK) | 归属的资金账户ID |
| timestamp | REAL | 快照 Unix 时间戳 |
| total_assets | REAL | 记录当时的资产总值 |
| cash | REAL | 记录当时的可用现金 |
| buying_power | REAL | 记录当时的购买力 |
| positions_val | REAL | 记录当时的持仓总市值 |

🧾 4. 交易流水记录表 (trade_ledger)
类型: Stream | 主键: order_id | 更新频率: 低 (仅在订单完全成交 Fill 时写入)
描述: 绝对客观的交易记录本。每一张发票都必须盖上归属资金账户的“公章”。

| 字段名 | 类型 | 说明 | 范例 |
| --- | --- | --- | --- |
| order_id | TEXT (PK) | 券商底层实际订单号 | "FUTU_74366201_1" |
| account_id | TEXT (FK) | 消耗资金的账户ID | "11223344_HK" |
| symbol | TEXT | 交易标的 | "HK.03690" |
| action | TEXT | 买卖方向 | "BUY" 或 "SELL" |
| price | REAL | 实际成交均价 | 76.95 |
| qty | INTEGER | 实际成交总数 | 100 |
| commission | REAL | 平台费+印花税+交易金等总和 | 28.45 |
| timestamp | REAL | 券商确认成交的时间戳 | 1773028508.6 |

🧠 5. AI 决策记忆海马体 (ai_decision_memory)
类型: Stream | 主键: event_id | 更新频率: 随 AI 唤醒频率
描述: 为 AI 量身打造的“黑匣子”与“记忆库”，支撑其进行复盘与进化。

| 字段名 | 类型 | 说明 | AI 进化阶段 |
| --- | --- | --- | --- |
| event_id | TEXT (PK) | 总线中流转的 SignalEvent ID | 基础 |
| symbol | TEXT | 思考的标的 | 基础 |
| action | TEXT | 思考得出的结论 | 基础 |
| confidence | REAL | AI 给出的置信度 (0-100) | 基础 |
| market_context | JSON | 决策瞬间的行情指标快照 | 阶段一：情景还原 |
| original_reasoning | TEXT | AI 原生英文思维链 | 阶段一：逻辑追溯 |
| executed_account_id | TEXT(FK) | [回环] 最终分配给哪个账户执行 | 基础 |
| executed_order_id | TEXT(FK) | [回环] 最终生成的真实订单号 | 基础 |
| pnl_percentage | REAL | [回写] 该笔决策带来的最终盈亏 | 阶段二：裁判依据 |
| post_reflection | TEXT | [回写] 盘后“裁判 AI”的复盘总结 | 阶段二：反思沉淀 |
| lesson_extracted | TEXT | [回写] 从反思中提炼的通用规则 | 阶段三：RAG 记忆池 |
| lesson_embedding | BLOB | [回写] 通用规则的向量化表示 | 阶段三：RAG 记忆池 |
| created_at | DATETIME | 思考产生的时间 | 基础 |

四、 核心读写规范 (Operation Guidelines)

1. 持仓状态同步 (UPSERT 原则)

每次监听到 AccountSyncEvent，写入 account_positions 表时必须使用以下 SQL 逻辑（以 SQLite 为例）：

```SQL
INSERT INTO account_positions (account_id, symbol, qty, can_sell_qty, avg_cost, market_val, unrealized_pl)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(account_id, symbol) DO UPDATE SET
    qty=excluded.qty,
    can_sell_qty=excluded.can_sell_qty,
    avg_cost=excluded.avg_cost,
    market_val=excluded.market_val,
    unrealized_pl=excluded.unrealized_pl,
    updated_at=CURRENT_TIMESTAMP;
```

1. 前端看板数据读取 (Read Only)

前端看板（Streamlit/Dash）的 ACTIVE HOLDINGS 面板，严禁计算流水，必须直接且单纯地读取状态表：

```SQL
SELECT symbol, qty, market_val FROM account_positions WHERE qty > 0 AND account_id = '指定战区';
```

1. 数据保留策略 (Retention Policy)

broker_accounts 与 account_positions：体积恒定，永久保存。

trade_ledger 与 ai_decision_memory：属于高价值数据，用于 AI 自我进化，建议全部永久保存。

account_history：可按季度归档或降采样（例如将 5 分钟级别合并为 1 小时级别）以节省空间。

---

## 附件：AI 大脑进化蓝图 (The AI Evolution Roadmap)

该数据库架构的核心是支撑 AI 实现“长期记忆”与“自我进化”。此过程分为三步：

### 阶段一：情景记忆记录 (Episodic Memory)
**机制**: 如飞行记录仪（黑匣子），精确记录 AI 决策时的所有信息。
**涉及字段**: `market_context`, `original_reasoning`。
**价值**: 这是系统复盘和进化的地基。没有可靠的现场记录，一切无从谈起。

### 阶段二：盘后批判者循环 (The Critic Loop)
**机制**: 每日收盘后，启动一个独立的“裁判 AI”，审视当天亏损的交易。它会读取`market_context`和`original_reasoning`，结合`pnl_percentage`（从`trade_ledger`计算回写），分析决策失误，并生成一份“血泪教训”总结。
**涉及字段**: `pnl_percentage` (输入), `post_reflection` (输出), `lesson_extracted` (输出)。
**价值**: 让系统具备自我反思能力，从错误中提炼规则。

### 阶段三：RAG 盘前记忆注入 (Retrieval-Augmented Generation)
**机制**: 在未来交易中，当遇到相似行情时，系统先将当前行情向量化，在`ai_decision_memory`表中通过`lesson_embedding`字段进行相似度检索。找到最相关的历史教训 (`lesson_extracted`)，并将其注入到交易 AI 的 Prompt 中，以作提醒。
**涉及字段**: `lesson_embedding` (输入), `lesson_extracted` (输出)。
**价值**: 真正实现“吃一堑，长一智”，让 AI 不在同一个地方跌倒两次，实现策略的长期迭代进化。

