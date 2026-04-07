# 🛡️ 工业级风控引擎配置指南

在量化系统中，“如何不亏钱”比“如何赚钱”具有更高的系统级优先级。本指南将帮助你理解和配置系统的合规与风控网络，即所谓的“三维防锯齿装甲”。

这套装甲横跨交易生命周期的三个不同阶段：**交易前（策略层）**、**交易中（执行层）**和**交易后（持仓层）**。

## ⚖️ 阶段一：前置合规引擎 (`ComplianceRuleEngine`)

这是在 AI 大脑被唤醒之前就已部署的物理海关检查站。它采用快速失败机制（基于 DAG 并发）；如果任何单一规则验证失败，后续的所有验证都将被取消，以避免浪费昂贵的 LLM Token 算力资源。

### 核心规则库 (`rules.py` -> `PreFlightContext`)

*   **`MarketTimeRule` (交易时段拦截)**: 严格拦截常规交易时段之外的操作（如美股周末或盘前/盘后）。它会直接让大模型休眠以节省成本。
*   **`VolatilityWakeupRule` (死水唤醒拦截)**: 防止在死水般的市场中频繁交易。如果自上次评估以来，当前价格的波动幅度小于可配置的阈值（如 0.3%），且没有新闻催化剂，它将拒绝唤醒 AI。
*   **`MeetingCooldownRule` & `SignalCooldownRule` (会议与信号冷却)**: 防止 AI 在短时间内对同一标的进行重复分析，作为防止 Token 燃烧的保护机制。
*   **`LogicPositionRule` (逻辑底仓拦截)**: 根据当前持仓验证基本意图（例如，如果在真实持仓为 0 时尝试 `SELL` 卖出，或在达到最大持仓上限时尝试 `BUY` 买入，都会被拦截）。
*   **`MacroRegimeRule` (宏观大势镇压)**: 根据市场状态压制交易。当市场处于 `BEAR_CRASH`（暴跌市）且空仓时，它会物理阻断 AI 唤醒，防止大模型“接飞刀”。
*   **`TrendFilterRule` (趋势过滤器)**: 作为右侧确认工具。在单边下跌趋势中，如果当前价格低于 EMA20 中期均线，它会物理拒绝所有买入意图。
*   **`GlobalCircuitBreakerRule` (全局拔网线熔断)**: 全局系统级开关。它监控总资产的高水位线，如果单日回撤超过设定阈值（如 8%），则强制全系统进入 24 小时的休眠状态。

### 💡 开发指南：如何编写自定义前置规则

如果你想添加一条诸如“周五下午禁止开新多仓”的规则：

1.  **在 `rules.py` 中继承 `BaseRule`:**

    ```python
    from src.plugins.risk.rules import BaseRule, PreFlightContext
    from datetime import datetime
    import pytz

    class FridayNoTradeRule(BaseRule):
        def evaluate(self, ctx: PreFlightContext) -> None:
            if ctx.is_rejected or ctx.action != "BUY":
                return

            # 转换为美东时间
            ny_tz = pytz.timezone('America/New_York')
            now_ny = datetime.fromtimestamp(ctx.current_time, ny_tz)
            
            if now_ny.weekday() == 4 and now_ny.hour >= 14:
                ctx.reject(
                    "为避免周末黑天鹅事件，周五 14:00 (EST) 后禁止建立新的多头头寸。"
                )
    ```

2.  **将新规则挂载到流水线中 (`compliance_engine.py`):**

    ```python
    self.post_decision_pipeline: List[Any] = [
        GlobalCircuitBreakerRule(self),
        FridayNoTradeRule(), # 挂载你的自定义新规则
        PenaltyBoxRule(self.signal_cooldown, self.last_signal_time),
        # ... 其他规则
    ]
    ```

---

## 🛑 阶段二：执行层物理风控管线 (`RiskPipeline`)

这是订单发送给券商前几毫秒的最终物理屏障。它以无状态模式运行，直接读取实时的投资组合内存账本，以验证额度并拦截高并发下的资金幻觉。

### 极端执行防御法则 (`OrderContext`)

*   **Whipsaw VETO (极速洗盘硬熔断)**: 记录每个标的最后一次成交的方向。如果反向订单在特定的冷却期（如 1 小时）内到达，它会剧烈拒绝该订单，以防止在剧烈震荡的横盘市场中被来回双杀（被“洗盘”）。
*   **Pre-Authorization Lock (内存级预授权资金冻结)**: 为了防止高并发买单超出实际可用现金（购买力幻觉），它会在订单获批时瞬间在内存中锁定所需资金 (`frozen_amount`)。如果订单在 30 秒后失败或超时，资金将被释放。
*   **Portfolio Kill-Switch (50% 大盘总仓位物理刹车)**: 追踪每日累计的买入意图暴露。如果新的买入订单将导致当日部署的资金超过*总资产价值*的 50%，系统将物理拉闸，防止在黑天鹅日发生集中爆仓。
*   **`SystemHealthRule` (OOM 与网络延迟物理熔断)**: 监控系统遥测指标。如果内存 (RAM) 使用率超过 90% 或 API 延迟超过 2.0 秒，它将强制拒绝所有新的 *BUY* 订单（允许紧急平仓撤退，但防止在严重滑点下建立新仓位）。
*   **`VaRBasedRiskRule` (VaR 风险价值拦截)**: 实时评估风险价值 (VaR)。如果预估的 VaR 比例超过预设上限（如 8%），则阻止进一步的风险敞口累积。
*   **`SymbolConcentrationRule` (单一标的集中度限制)**: 确保没有任何单一标的的权重超过极值限制（例如，占总资产的 25%）。
*   **`CapitalSizingRule` (资金与手数拦截)**: 确保订单数量符合券商的一手股数（Lot Size，防止在不支持的地方买出碎股），并确保有足够的现金（包含对市价单 2% 的滑点缓冲）。
*   **`NakedShortRule` (防底层真实物理裸空)**: 针对底层券商真实持仓的最后一道物理检查，严格禁止裸卖空。

---

## ⚔️ 阶段三：后置动态风控管家 (`DynamicRiskManager`)

这是订单成交*后*激活的“贴身保镖”。它运行在独立的组件中，监听 `TickEvent` 以管理敞口头寸，并确保系统在重启后不会失去记忆。

### 五大实时防御机制

*   **ATR 追踪止损 (单向棘轮)**: 建仓后，初始止损线设为 `现价 - 2*ATR`。随着价格创出新高，止损线会自动上移（棘轮机制）。它只上不下。
*   **阶梯保本触发器 (Break-Even 1R)**: 当未实现利润达到初始风险敞口的 1 倍 (1R) 时，止损线会被强制移动到略高于建仓价的位置（覆盖手续费），确保该笔交易立于不败之地。
*   **阶梯锁润减仓 (Scale-Out 2R/3R)**: 当未实现利润达到风险敞口的 2 倍或 3 倍时，系统将自动触发部分平仓订单，锁定部分头寸（如 50%）的利润，让剩余的利润继续奔跑。
*   **时间耗散离场**: 如果一个头寸持有的时间超过了预设的 K 线根数（例如 24 根 K 线），并且仍然处于亏损状态或在成本区附近停滞不前，它将被视为一次失败的交易，并被市价强制清仓以释放资金。
*   **指数退避惩罚箱 (小黑屋)**: 如果一个标的被风控止损或强平出局，将触发指数退避惩罚（并广播 `PenaltyBoxEvent` 事件）：
    *   *首次亏损*: 关入小黑屋，冷却 4 小时。
    *   *第二次亏损 (24小时内)*: 深度封印 24 小时。
    *   *第三次亏损 (24小时内)*: 被判定为股性极其恶劣，封禁至下周（168 小时）。

> 🚨 **容灾警告 (SQLite WAL)**
>
> 为了在断电或崩溃中存活，`ComplianceRuleEngine`（冷却时间、惩罚箱、高水位线）和 `DynamicRiskManager`（追踪止损线、连亏记录）的所有关键状态都会使用 `aiosqlite` 异步物理落盘到中央数据库 (`data/quant_system.db`)。
> 
> **请勿随意删除 `data/quant_system.db`**，否则将导致系统丢失当前活跃头寸的止损线记忆和惩罚箱判决，让你的本金直接暴露在风险之中！