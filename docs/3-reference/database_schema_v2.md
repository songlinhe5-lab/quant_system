# 🗄️ 数据库字典 (Database Schema V6.5)

本系统采用 `aiosqlite` 异步物理落盘，采用 DAO 模式管理。为了防止并发锁死，数据库启用了 `WAL` (Write-Ahead Logging) 模式。

数据库文件默认路径：`data/quant_system.db`

以下是核心领域数据表的物理结构字典：

## 1. 账户与资金域 (Account & Funds)

系统采用了**元数据与高频资金快照分离**的设计。

### `broker_accounts` (券商账户元数据表)
| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `acc_id` | TEXT (PK) | 账户唯一标识 |
| `trd_env` | TEXT | 交易环境 (如 REAL, SIMULATE) |
| `acc_type` | TEXT | 账户类型 (如 MARGIN, CASH) |
| `uni_card_num` | TEXT | 统一卡号 |
| `security_firm` | TEXT | 所属券商 (如 FUTU, IB) |
| `acc_status` | TEXT | 状态 (如 NORMAL) |
| `created_at` | DATETIME | 创建时间 |

### `account_funds` (资金高频快照表)
*外键关联 `broker_accounts(acc_id)`，级联删除*
| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `acc_id` | TEXT (PK) | 账户 ID |
| `currency` | TEXT | 币种 (USD, HKD) |
| `total_assets` | REAL | 总资产 |
| `cash` | REAL | 现金结余 |
| `power` | REAL | 综合购买力 (包含融资额度) |
| `market_val` | REAL | 证券市值 |
| `unrealized_pl` | REAL | 未实现盈亏 |
| `realized_pl` | REAL | 已实现盈亏 |

### `account_cash_flow` (现金流水表)
记录出入金、利息、股息等现金变动。

---

## 2. 持仓与风控域 (Positions & Risk)

### `account_positions` (持仓快照表)
| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `position_id` | INTEGER (PK) | 自增 ID |
| `acc_id` | TEXT | 账户 ID |
| `symbol` | TEXT | 标的代码 (如 US.AAPL) |
| `position_side` | TEXT | 多空方向 (LONG/SHORT) |
| `qty` | REAL | 持仓数量 |
| `cost_price` | REAL | 持仓成本价 |
| `pl_ratio` | REAL | 盈亏比 |

### `account_trading_limits` (风控额度表)
记录个股的极限购买力和做空限制，发单前风控引擎会查询此表。

### `stock_margin_rates` (标的融资数据表)
记录全市场标的融券费率 (`short_fee_rate`) 和做空余量 (`short_pool_remain`)。

---

## 3. 交易与历史流水域 (Trading Ledger)

### `trade_ledger` (交易执行流水表)
所有真实成交的物理账本。
| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `order_id` | TEXT (PK) | 券商或系统订单 ID |
| `account_id` | TEXT | 账户 ID |
| `symbol` | TEXT | 交易标的 |
| `action` | TEXT | BUY / SELL |
| `price` | REAL | 成交均价 |
| `qty` | REAL | 成交数量 |
| `commission`| REAL | 手续费滑点 |

---

## 4. AI 记忆与反思域 (AI & RAG)

### `ai_decision_memory` (AI 决策海马体表)
**RAG 进化机制的核心数据源。** 记录了 AI 每一次下达交易指令时的所思所想，并在交割后回写盈亏比，提取反思教训。
| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `event_id` | TEXT (PK) | 决策事件唯一追踪 ID |
| `action` | TEXT | 决策意图 |
| `confidence` | REAL | 决策置信度 |
| `original_reasoning`| TEXT | AI 原始的分析与推理逻辑 |
| `features_json` | TEXT | 决策瞬间的量价特征快照 |
| `executed_order_id` | TEXT | 绑定的最终物理成交单号 |
| `pnl_percentage` | REAL | 真实交割平仓后的盈亏比 |
| `lesson_extracted`| TEXT | 后置 RAG 反思提取出的教训 |

### `ai_token_ledger` (算力审计表)
记录 `prompt_tokens` 和 `completion_tokens`，用于精确核算大模型 API 调用成本。

---

## 5. 监控与遥测域 (System Telemetry)

### `system_telemetry` (系统健康度时序表)
| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `cpu_usage` | REAL | CPU 占用率 |
| `ram_usage` | REAL | 内存占用率 |
| `net_latency_ms`| REAL | 网络延迟 |
| `proc_latency_ms`| REAL | 处理延迟 |

> ⚠️ 数据库包含自动瘦身机制 (`prune_telemetry_data`)，默认仅保留近期遥测数据以防止体积膨胀。