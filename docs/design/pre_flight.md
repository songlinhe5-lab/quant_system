🌌 Quant Empire - 交易生命周期统一拦截矩阵 (V4.0)

一、 核心痛点与破局思路

在先前的架构中，风控逻辑散落在各处：

策略代码里硬编码了 _is_market_open 和 cooldown 的 if-else 校验。

风控引擎里维护了资金、碎股等物理拦截。
这种“散装”状态不仅难以维护，而且边界模糊。

终极解法：建立一套统一的 Rule Engine (规则引擎) 协议，然后将其部署为三大拦截防线。

二、 三道防线 (The Three Lines of Defense)

通过这三道防线，我们将“逻辑校验”和“物理校验”完美分离，既保护了本金，又极大地节省了大模型的 API 调用成本。

🛡️ 第一道防线：前置唤醒拦截 (Pre-Inference Filter)

部署位置：AIAgentStrategy (接收 Tick 时)

核心职责：在唤醒昂贵的 AI 大模型之前进行拦截。

适用规则：

MarketTimeRule：当前是否在交易时段？(拒绝死水行情)

MeetingCooldownRule：距离上次召开 AI 内阁会议是否还在冷却期？(拒绝过度消耗 Token)

拦截收益：零成本阻挡无效计算。

🛡️ 第二道防线：意向信号拦截 (Pre-Signal Filter)

部署位置：AIAgentStrategy (AI 输出结论后，发送到 EventBus 之前)

核心职责：在 AI 做出决策后，核对业务逻辑状态是否允许发射该信号。

适用规则：

SignalCooldownRule：同方向信号是否发送过于频繁？

MaxPositionRule：AI 喊 BUY，但当前仓位已达系统上限？(阻断)

ZeroPositionRule：AI 喊 SELL，但当前根本没有底仓？(阻断)

拦截收益：防止无意义的信号在总线上造成拥堵，化解 AI 的“持仓幻觉”。

🛡️ 第三道防线：后置物理拦截 (Execution Risk Filter)

部署位置：RiskPipeline (接收到凯利公式计算完的最终订单时)

核心职责：订单到达券商前的最后一道生死防线。基于真实的、绝对的内存账本进行物理核查。

适用规则：

CapitalSizingRule：账户里的真金白银还够不够？是否满足该市场的整手限制？

NakedShortRule：是否试图卖空未持有的股票？

拦截收益：绝对的资金安全与合规保障。

三、 架构优势

代码极度纯净：策略文件 (ai_agent_strategy.py) 中不再有任何恶心的 if-else 时间判断和仓位计算，全部浓缩为 rule.evaluate(ctx)。

规则无限横向扩展：未来想加一个“波动率熔断规则”或“黑名单规则”，只需要在 rules.py 中写一个新类，然后像乐高积木一样插进对应的防线数组里即可。