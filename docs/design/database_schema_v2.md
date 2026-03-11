🗄️ Quant Empire 核心数据库架构白皮书 (v2.0)

版本: v2.0 (多账户/状态流分离架构)
设计目标: 彻底消除前端与底层的“账本撕裂”，支持机构级跨市场（港/美/A股）多资金账户的独立路由与结算，形成 AI 决策到订单执行的完美闭环。

一、 核心架构哲学：State (状态) 与 Stream (流) 的绝对隔离
在 v1.0 架构中，我们将流水（Stream）与状态（State）混为一谈，导致看板显示“幻觉仓位”。v2.0 架构引入了现代高频交易系统最核心的设计模式：

状态表 (State - 绝对真理池)：

特点：永远只保留最新的一行数据，采用 UPSERT（存在则更新，不存在则插入）或 TRUNCATE + INSERT（全量覆盖）进行写入。

代表：broker_accounts (资金账户当前状态)、account_positions (当前持仓明细)。

用途：风控拦截（防裸空、仓位超限）、Dashboard 实时雷达展示。

真理来源：券商 API 是唯一真理 (Single Source of Truth)。本地不进行加减推算，券商推什么，这里就存什么。

时序流表 (Stream - 历史记录仪)：

特点：Append-Only（只增不改），数据如流水般不断插入。

代表：account_history (资金曲线快照)、trade_ledger (交易流水)、ai_decision_memory (AI思维链记录)。

用途：绘制 NAV 收益曲线、盘后 PnL 回撤归因分析、AI 胜率复盘。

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
| unrealized_pnl | REAL | 账户总维度未实现盈亏 | +150.00 |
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
| unrealized_pnl | REAL | 单标的未实现盈亏 | +1000.00 |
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
描述: 将 AI 视作一个独立的“思考引擎”。它先提出建议，路由网关去执行，执行完毕后通过更新外键形成认知闭环。

| 字段名 | 类型 | 说明 | 范例 |
| --- | --- | --- | --- |
| event_id | TEXT (PK) | 总线中流转的 SignalEvent ID | "SIG_HK00700_123" |
| symbol | TEXT | 思考的标的 | "HK.00700" |
| action | TEXT | 思考得出的结论 | "BUY" |
| confidence | REAL | AI 给出的置信度 (0-100) | 85.5 |
| original_reasoning | TEXT | DeepSeek 原生英文思维链 | "MACD crossed up..." |
| features_json | TEXT | 决策那一瞬间的各项指标数值集 | '{"MA20": 510, ...}' |
| lesson_extracted | TEXT | 思考得出的结论 | "BUY" |
| lesson_embedding | TEXT | 思考得出的结论 | "BUY" |
| pnl_percentage | REAL | 思考得出的结论 | 0.05 |
| executed_account_id | TEXT(FK) | [回环字段] 最终分配给哪个账户执行 | "11223344_HK" |
| executed_order_id | TEXT(FK) | [回环字段] 最终生成的真实订单号 | "FUTU_74366201_1" |
| created_at | DATETIME | 思考产生的时间 | 2026-03-11 10:15:00 |

四、 核心读写规范 (Operation Guidelines)

1. 持仓状态同步 (UPSERT 原则)

每次监听到 AccountSyncEvent，写入 account_positions 表时必须使用以下 SQL 逻辑（以 SQLite 为例）：

```SQL
INSERT INTO account_positions (account_id, symbol, qty, can_sell_qty, avg_cost, market_val, unrealized_pnl)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(account_id, symbol) DO UPDATE SET
    qty=excluded.qty,
    can_sell_qty=excluded.can_sell_qty,
    avg_cost=excluded.avg_cost,
    market_val=excluded.market_val,
    unrealized_pnl=excluded.unrealized_pnl,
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
