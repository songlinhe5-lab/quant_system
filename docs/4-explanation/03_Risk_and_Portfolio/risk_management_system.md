# 🛡️ 机构级可扩展风控系统设计方案 (Risk Management Pipeline)

## 1. 核心架构痛点
当前的 `SimpleRisk` 是单体结构，随着风控规则的增加（防裸空、防高频、最大回撤锁、黑名单拦截等），代码将急剧膨胀，且规则之间容易产生耦合，难以单独开启/关闭某项测试。

## 2. 架构升级：责任链管线模式 (Pipeline Pattern)
将 `SimpleRisk` 升级为 `RiskManager`（风控大闸）。它本身不写具体的风控逻辑，而是作为一个**容器**，装载一系列独立的 `BaseRiskRule`。

### 2.1 基础契约定义
所有风控规则必须实现以下接口：
```python
class BaseRiskRule(ABC):
    @abstractmethod
    def evaluate(self, signal: SignalEvent, context: SystemContext) -> SignalEvent | None:
        """
        评估信号。
        - 返回原 signal: 完全通过
        - 返回修改后的 signal (如 qty 被削减): 降级放行
        - 返回 None: 直接拦截/击毙
        """
        pass
```

###2.2 核心风控规则库 (Rules Library)
系统将内置以下相互独立的风控插件：

NakedShortRule (防裸空锁): 拦截试图卖出超过可用持仓的信号。如果只有 100 股，AI 喊卖 200 股，该规则将其强制降级为卖 100 股。

MaxPositionRule (仓位上限锁): 防止单只股票仓位超过总资产的 X%（如 30%），防范单点爆破风险。

FrequencyLimitRule (高频打流锁): 记录最近 N 秒内对该标的的下单次数，超过阈值则拦截，防止 AI 陷入“买卖买卖”的无限死循环（精神分裂）。

DrawdownLockRule (回撤熔断锁): 监听系统全局最大回撤，如果账户日内亏损超过 X%（如 5%），直接返回 None 拦截一切买入信号，并可能触发强制清仓。

###2.3 评估流转机制
RiskManager.on_signal(event) 触发时：

Plaintext
SignalEvent ──▶ [防裸空锁] ──▶ [仓位上限锁] ──▶ [高频打流锁] ──▶ OrderEvent ──▶ 发送给网关
               (降级仓位)        (通过)          (通过)
一旦某一步返回 None，管线立刻终止，并抛出 RiskRejectEvent 记录入库，供盘后分析 AI 的“违规行为”。

--------

📊 凯利公式的核心逻辑 ($f^* = p - \frac{1-p}{b}$)

$p$：获胜概率。我们将直接使用 AI 探员经过多智能体议会辩论后给出的置信度 (Confidence Score)。

$b$：预估盈亏比 (Win/Loss Ratio)。比如设为 1.5，代表冒 1 元的风险去赚 1.5 元。

$f^*$：应该动用总资产的百分比。

安全降级 (Quarter Kelly)：为了防止黑天鹅和 AI 蜜汁自信导致的全仓覆灭，我们采用机构标配的 1/4 凯利仓位，兼顾高收益与低回撤。