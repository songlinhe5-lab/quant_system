# v0.6.1 动态仓位与凯利公式架构设计 (Dynamic Kelly Sizing)

## 1. 背景与痛点
在 v0.5 及之前的版本中，AI (DeepSeek) 已经具备了输出 `Confidence` (置信度) 的能力，但系统在执行层面并没有利用这个高价值数据，而是采用了固定股数（如每次买入 100 股）的低效模式。
这导致：
* 高胜率机会时，资金利用率不足，利润无法放大。
* 低胜率机会时，暴露过量风险。

## 2. 核心数学模型：降维的凯利公式
标准凯利公式用于计算在多次博弈中使资金几何增长率最大化的下注比例：

$$f^* = \frac{bp - q}{b}$$

* **$f^*$**: 建议的资金投入比例 (0 到 1 之间)。
* **$p$**: 获胜的概率。
* **$q$**: 失败的概率 ($1 - p$)。
* **$b$**: 赔率或盈亏比 (赢的时候赚的钱 / 输的时候亏的钱)。

### 2.1 参数在 AI 系统中的映射映射
* **胜率 $p$**：直接映射为 DeepSeek 返回的 `Confidence` (转化为小数，如 75% -> 0.75)。
* **盈亏比 $b$**：在我们的 5 分钟级别短线策略中，设定一个预期的风控盈亏比锚点，默认 $b = 1.5$ (即止盈空间是止损空间的 1.5 倍)。

### 2.2 工业级修正：分数凯利 (Fractional Kelly)
纯粹的凯利公式非常激进（动辄建议满仓）。金融界普遍采用 **“分数凯利”** 来控制回撤。我们将引入一个 `kelly_fraction` (如 0.25，即四分之一凯利) 作为降落伞：

$$f_{actual} = f^* \times \text{Kelly Fraction}$$

**举例演算：**
假设 AI 输出 BUY，置信度 $p = 0.65$ (65%)，预设盈亏比 $b = 1.5$。
1. $q = 1 - 0.65 = 0.35$
2. $f^* = (1.5 \times 0.65 - 0.35) / 1.5 = (0.975 - 0.35) / 1.5 = 0.625 / 1.5 \approx 0.416$ (建议仓位 41.6%)
3. 应用 1/4 分数凯利 ($0.25$)：$f_{actual} = 0.416 \times 0.25 = 0.104$。
**结论：系统将动用总资金的 10.4% 执行本次 BUY 操作。**

## 3. 架构改造路径 (Execution Plan)

### Phase 1: 契约层升级 (Data Models)
修改 `src/core/models.py` 中的 `SignalEvent`。
* **增加字段**: `target_weight` (目标仓位比例，如 0.104)。
* **意义**: 策略引擎不再只传递“买什么”，还要传递“买多重”。

### Phase 2: 大脑层升级 (AIAgentStrategy)
修改 `src/plugins/strategies/ai_agent_strategy.py`。
* **引入凯利计算器**: 解析大模型返回的 `Confidence`，动态计算出 `target_weight`。
* **边界保护**: 如果置信度低于 50% ($p < 0.5$)，凯利公式算出来是负数，直接强制转为 HOLD，不予发单。

### Phase 3: 执行层升级 (MemoryPortfolio / FutuBroker)
当收到带有 `target_weight` 的 `SignalEvent` 时：
1. 从 `MemoryPortfolio` 获取当前总资产 (Total Assets)。
2. 计算目标市值：`Target Value = Total Assets * target_weight`。
3. 计算需买入的股数：`Target Shares = Target Value / Current Price`。
4. **对齐交易所规则**：将股数向下取整，使其成为该股票 **“一手 (Lot Size)”** 的整数倍（例如腾讯一手是 100 股）。

## 4. 防护机制 (Safety Nets)
1. **单次极值锁**：单次交易 $f_{actual}$ 绝对不能超过 30%。
2. **零股拦截**：如果算出的资金不足以买入该股票的“1手”，直接取消订单，防止产生碎股导致退单报错。

---------

🔬 调研一：凯利公式 + LLM 置信度，是业界顶流吗？

结论：数学框架是绝对的华尔街顶流（圣杯），但“直接把 LLM 的输出当概率”存在致命缺陷，需要打补丁。

纯数学视角的顶流地位：

凯利公式 (Kelly Criterion) 是包括文艺复兴 (Renaissance Technologies)、Citadel 在内的顶级对冲基金进行资金分配的底层逻辑。

分数凯利 (Fractional Kelly)（通常使用 1/4 或 1/2 凯利）更是业界共识。因为现实世界中，你的胜率 $p$ 和盈亏比 $b$ 永远是估计值。全仓凯利一旦估计错误就会破产，而分数凯利在牺牲极小部分复合增长率的情况下，能大幅降低波动率。

AI 原生视角的致命缺陷 (LLM Overconfidence)：

业界最新的顶级学术论文（如彭博社量化团队的研报）指出：大语言模型（LLM）天生具有“过度自信 (Overconfidence)”的缺陷。

如果 DeepSeek 告诉你 Confidence: 90%，它真实的统计学胜率可能只有 60%。如果我们直接把 0.9 代入凯利公式，会导致仓位严重超载。

🛡️ 顶流方案的进化（我们需要加的补丁）：在接下来的实现中，我们必须引入置信度校准 (Confidence Calibration) 因子。

$$p_{actual} = \text{Base\_Win\_Rate} + (\text{LLM\_Confidence} - 0.5) \times \text{Calibration\_Factor}$$

(即：不完全相信 AI 的 90%，而是将其打折为更理性的胜率。)

🏗️ 调研二：架构是否需要拆分？(AIAgent 与 Risk)

结论：你的直觉 100% 正确！目前的方案会让 AIAgentStrategy 变得极其臃肿，且严重违反单一职责原则 (SRP)！

在业界最成熟的量化架构（如 WorldQuant 的标准体系，或开源的 QuantConnect 框架）中，一个完整的交易决策必须经过 4 个完全独立的高墙：

Alpha 模型 (大脑)：只负责“预测”。（告诉系统：我 80% 确信腾讯会涨）。

Sizer 模型 (算盘)：只负责“算钱”。（拿到 80% 确信度，结合账户剩余 100 万现金，算出应该买 15% 的仓位）。

Risk 模型 (盾牌)：只负责“否决”。（看到 15% 的买单，检查发现大盘跌破年线或触发了单日回撤，直接把单子砍成 0%）。

Execution 模型 (刀刃)：只负责“买入”。（把 15% 仓位翻译成真实的 300 股，发给富途）。

-------------

💡 极客级架构重构方案 (v0.6.1 修正版)
为了匹配你的架构洁癖，我们不对 AIAgentStrategy 动刀，而是新增一个组件，并梳理事件流。

核心组件重组：
AIAgentStrategy (纯粹的 Alpha 矿工)

职责：只读 K 线和新闻，产出带有 confidence 的 SignalEvent。

改动：0 改动。让它保持现有的纯粹。

KellyPositionSizer (新增：纯粹的资金分配官)

职责：监听 SignalEvent。根据凯利公式、AI 置信度、和当前 MemoryPortfolio 的总资产，将“抽象的信号”转化为“具体的权重”。

产出：发出 OrderRequestEvent(symbol, target_weight)。

RiskPipeline (重构版的盾牌)

职责：监听 OrderRequestEvent。进行一系列 Rule 检查（防裸空、防高频、回撤锁）。

动作：如果通过，则将其转化为真正的 OrderEvent(symbol, shares) 发给富途；如果不通过，直接丢弃并打日志。

🔄 全新事件流转链：
Tick -> AIAgentStrategy 🧠 -> 发出 SignalEvent(BUY, 80%)
-> KellyPositionSizer 🧮 -> 发出 OrderRequestEvent(BUY, weight=0.15)
-> RiskPipeline 🛡️ -> 检查无误，算出刚好等于 300 股 -> 发出 OrderEvent(BUY, 300股)
-> FutuBroker ⚔️ -> 真正下单成交。