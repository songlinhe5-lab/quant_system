# 🏦 账户数据结构设计 (Account Schema Design)

在 Quant Empire V6.5 架构升级中，我们在底层物理数据库 (`DatabaseManager`) 层面实现了**“账户与资金的严格分离”**。

此设计是为了应对高并发流式数据推送和多账户管理而进行的防腐层改造。

## 1. 为什么分离？(Why Separate?)

早期架构中，账户属性（如开户券商、账户类型）与账户资金（如总资产、可用现金）被揉在一个巨大的字典或表中。

随着系统接入 Futu OpenD 的流式 WebSocket 推送，资金快照 (Funds) 的更新频率高达数毫秒一次，而账户属性 (Metadata) 几乎是静态的。如果两者不分离，会导致极大的数据库写锁竞争和冗余 I/O。

## 2. 物理分离结构 (Physical Structure)

### 表 1：账户元数据 (`broker_accounts`)
**职责：** 存储极少变更的静态属性。
*   **acc_id** (Primary Key): 账户唯一标识。
*   **trd_env**: `REAL` (实盘) 或 `SIMULATE` (模拟)。
*   **acc_type**: `MARGIN` (融资融券) 或 `CASH` (现金账户)。
*   **security_firm**: 券商标识，如 `FUTU`, `IB`。

### 表 2：资金高频快照 (`account_funds`)
**职责：** 承载高频的资产变动更新，利用 SQLite WAL 模式进行无锁覆盖。
*   关联: `FOREIGN KEY (acc_id) REFERENCES broker_accounts(acc_id) ON DELETE CASCADE`
*   包含: `total_assets`, `cash`, `power` (购买力), `market_val` (市值), `unrealized_pl` (未实现盈亏)。

## 3. 代码层面的向下兼容 (Upsert Routing)

为了不破坏现有的业务代码，`DatabaseManager` 在写入时实现了一个智能路由层 `upsert_broker_account()`：

```python
async def upsert_broker_account(self, acc_data: Dict[str, Any]) -> bool:
    # ...
    # 业务层依然传入一个大字典
    # 数据库层自动将其拆解并路由到两张不同的物理表中
    
    # 1. 写入账户元数据 (ON CONFLICT DO UPDATE)
    await db.execute(sql_meta, (...))
    
    # 2. 写入高频资金快照 (ON CONFLICT DO UPDATE)
    await db.execute(sql_fund, (...))
```

这种设计被称为**读写分离视角的读投影（Read Projection）**，既满足了底层性能需求，又保持了上层接口的简洁性。