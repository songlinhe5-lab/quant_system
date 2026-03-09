# ⚖️ 绝对账本对账与资产同步系统 (Ledger Reconciliation)

## 1. 核心架构痛点
系统本地维护的 `MemoryPortfolio`（影子账本）与券商底层的真实状态（绝对真理）在经历网络延迟、拒单、滑点、甚至隔夜分红后，必然会产生**“账本撕裂 (Ledger Drift)”**。如果 AI 基于错误的幻觉账本进行决策（比如以为自己有钱，其实没有），将导致连锁灾难。

## 2. 架构升级：主从核对机制 (Master-Slave True Sync)
确立核心原则：**券商 (FutuBroker) 是 Master，本地 (MemoryPortfolio) 是 Slave。**

### 2.1 同步触发器 (Sync Triggers)
对账不是一直进行的，而是在特定的**时间锚点**触发：
1. **冷启动同步 (Startup Sync)**: 系统刚启动连上券商网关时，发起第一次全量快照拉取。
2. **心跳同步 (Heartbeat Sync)**: 由 `RealTimeClock` 驱动，每隔 X 分钟（如 5 分钟），系统静默拉取一次券商账本。
3. **订单结算后同步 (Post-Fill Sync)**: 每次收到 `FillEvent`（成交回报）并本地结算完成后，延迟 2 秒发起一次校验，确保本次本地结算与券商扣款一致。

### 2.2 事件通信机制
`FutuBroker` 负责拉取券商 API，打包成 `AccountSyncEvent` 丢到总线：
```python
class AccountSyncEvent(Event):
    broker_name: str         # "FutuOpenD"
    total_assets: float      # 绝对总资产
    cash: float              # 绝对可用资金
    positions: Dict[str, int] # 绝对持仓字典 {"HK.00700": 100}
### 2.3 账本修正与漂移记录 (Drift Handling)
MemoryPortfolio.on_account_sync(event) 收到事件后：

计算误差：drift_cash = event.cash - self.cash

强制覆盖：无条件将本地 self.cash、self.positions 设为 event 里的值。

容忍度报警：如果 abs(drift_cash) > 10.0（误差超过 10 块钱），向移动端指挥室（飞书）发送 ⚠️ 账本撕裂告警，记录可能的滑点或未被系统捕捉的隐形扣费（如利息、数据费）。