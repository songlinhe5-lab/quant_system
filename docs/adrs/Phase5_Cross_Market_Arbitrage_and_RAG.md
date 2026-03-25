# **🗺️ Quant Empire \- Phase 5 开发蓝图 (跨市场套利与自我进化网络)**

【执行摘要】

在 Phase 4 中，我们赋予了系统物理风控的“肌肉”和 RAG 反思的“潜意识记忆”。系统目前能够稳定地运行在港美股市场，并提供全息的数据监控。

然而，经过极端的实盘压力测试（如地缘政治冲突引发的单边暴跌），系统暴露出静态权重分配、宏观感知盲区以及微观盘口透视不足等问题。

接下来的 Phase 5 开发，我们将主攻 **“强化学习优胜劣汰”**、**“7x24小时跨域套利”** 与 **“L2 微观结构对抗”**，让系统彻底具备自我进化的生命力与机构级的防弹装甲。

## **🏗️ 全局架构蓝图 (Global Architecture Blueprint)**

为了支撑 Phase 5 的复杂业务，系统架构将在四个核心维度进行升维：

💡 **感知层扩维 (Perception Layer)**

引入全天候流数据引擎。通过 CCXT 接入币安等 Crypto 网关；同时升级宏观雷达，纳入 VIX（恐慌指数）与原油（地缘政治指标），实现全频段共振探测。

💡 **决策层闭环 (Decision Layer \- RL Loop)**

构建基于 PnL 的反馈神经回路。链路为：Trade Ledger (真实交割单) ➔ AgentPerformanceTracker (纪委算分) ➔ DynamicWeightController (权重重分配) ➔ AIAgentStrategy (CIO合议庭)。彻底消灭硬编码权重。

💡 **微观执行降维 (Execution Layer \- L2 Game)**

引入 Smart Order Router (SOR) 智能路由与 HK Broker Queue 席位追踪。从盲目的市价吃单（Taker），进化为洞悉主力身份、主动挂单（Maker）的微观掠食者。

💡 **全域风控底线 (Risk Shield)**

建立 50% 资产敞口大盘物理熔断机制，防范 AI 在黑天鹅事件中的“抄底耗尽”风险。

## **🧬 核心模块一：智能体强化学习与达尔文机制 (Agent Darwinism & RL)**

【痛点背景】目前幕僚长收集探员意见时，权重是静态初始化的。我们需要引入强化学习 (RL) 的反馈机制，让探员的话语权随其历史预测的“准确率”进行动态浮动。

### **🛠️ Task 1.1: 探员战绩独立审计与奖励函数 (AgentPerformanceTracker)**

* **核心职责**：充当系统的“纪委”。在 SettlementEngine 算出真实盈亏后，提取历史 agent\_votes，执行奖励函数 (Reward Function)。  
* **🧮 奖励函数设计 (Reward Matrix)**：  
  * **盈利局 (PnL \> 0\)**：看对 \+1.0，观望 \-0.2 (错失惩罚)，看错 \-1.0。  
  * **亏损局 (PnL \< 0\)**：逆势看对(真理少数派) \+1.0，观望 \+0.5 (避险奖励)，看错 \-1.5 (血亏严惩)。

### **🛠️ Task 1.2: 动态权重自适应机制 (DynamicWeightController)**

* **核心职责**：通过指数移动平均 (EMA) 每日重置并微调探员的基础权重 ![][image1]。  
* **🧮 EMA 权重更新公式**：![][image2]  
* **❄️ 冰点休眠熔断**：当探员权重衰减至 ![][image3] 时，触发【降级休眠】，在接下来的 5 个交易日内强行关禁闭，节省 API 算力。

## **🌍 核心模块二：7x24 跨资产猎场与 Crypto 熔断机制**

【痛点背景】传统金融市场的休市带来了巨大的流动性断层。我们将接入加密资产网关，实现日不落跨域套利，同时引入衍生品独有的风控约束。

### **🛠️ Task 2.1: Crypto 物理网关与衍生品风控 (CryptoMarketProvider & CCXTBroker)**

* **核心职责**：接入 BTC/ETH 等核心数字资产永续合约 (Perpetual Futures) 的实时 Tick 与下单。  
* **🛡️ 加密专属风控防线**：  
  * **资金费率绞肉机 (Funding Rate)**：若做多费率 ![][image4]，硬性阻断建仓，防范缓慢吸血。  
  * **强平雷达 (Liquidation Distance)**：若现价距离爆仓价不足 8%，强制接管系统执行市价全平 (Market Close All)。

### **🛠️ Task 2.2: 跨市场联动套利策略 (CrossMarketArbitrageStrategy)**

* **核心逻辑**：捕捉 TradFi 与 Crypto 之间的 Lead-Lag 效应。若周末 Crypto 大盘连续净流入，周一美股盘前自动生成看多 MSTR 或 COIN 的高置信度预触发信号。

## **🧊 核心模块三：微观订单簿对抗与智能路由 (L2 Micro-Game & SOR)**

【痛点背景】仅凭 K 线与成交量，极易被主力的“对倒洗盘”与“假突破”诱骗。必须深入 L2 十档盘口。

### **🛠️ Task 3.1: 智能订单路由引擎 (SmartOrderRouter)**

* **核心职责**：化 Taker 为 Maker，主动提供流动性赚取返佣，压缩滑点摩擦。  
* **⚙️ SOR 状态机 (State Machine)**：  
  1. 探测盘口 ➔ 潜伏挂单 (Maker 买一) ➔ 15秒倒计时 ➔ 超时追价 (转 Taker 市价扫盘)。

### **🛠️ Task 3.2: 港股主力席位追踪 (HKBrokerTrackingTool)**

* **核心职责**：通过富途 API 获取十档盘口背后的经纪牌号 (Broker ID)。  
* **战术判定**：区分外资投行、南下资金（Smart Money）与散户券商（Dumb Money）。识破虚假放量，寻找真实的机构吸筹/派发安全垫。

## **☢️ 核心模块四：系统级核弹防御防线 (Systemic Risk Shield)**

【痛点背景】在极端地缘政治冲突下，局部技术面会完全失效，导致机器疯狂“接飞刀”耗尽可用资金。

### **🛠️ Task 4.1: 宏观雷达盲区修复 (Macro Resonance Upgrade)**

* **新增因子**：在宏观雷达中强制引入 **原油 (CL=F)** 与 **恐慌指数 (^VIX)**。  
* **熔断动作**：一旦 VIX 单日涨幅超 20% 或原油暴涨 5%，强制宏观探员投出 \<VETO\_EXECUTED\> 一票否决，全域锁死抄底动作。

### **🛠️ Task 4.2: 大盘总仓位刹车 (Portfolio Kill-Switch)**

* **核心防线**：在 RiskPipeline 的预授权资金锁中，新增 daily\_buy\_exposure 状态机。  
* **熔断动作**：单日累计开仓耗用资金一旦突破总资产的 50%，系统直接物理拒单，防范单边暴跌市中的并发满仓陷阱。

## **📦 技术栈与物理目录映射 (Dependencies & Structure)**

**增补依赖**: ccxt\>=4.2.0, websockets\>=12.0

**目录落点**:

src/  
 ├── core/  
 │   └── clients/  
 │       └── ccxt\_client.py               \# 🌟 \[Task 2.1\] 统一数字资产网关单例  
 ├── plugins/  
 │   ├── providers/market/  
 │   │   └── crypto\_market\_provider.py    \# 🌟 \[Task 2.1\] 24/7 Tick 行情推流泵  
 │   ├── brokers/  
 │   │   └── ccxt\_broker.py               \# 🌟 \[Task 2.1\] 币安/OKX 下单路由网关  
 │   ├── portfolio/  
 │   │   └── agent\_performance\_tracker.py \# 🌟 \[Task 1.1\] 探员战绩与胜率结算纪委  
 │   ├── strategies/components/  
 │   │   └── dynamic\_weight\_controller.py \# 🌟 \[Task 1.2\] 强化学习权重自适应器  
 │   ├── tools/  
 │   │   ├── macro\_tools.py               \# 🔄 \[Task 4.1\] 升级 VIX/原油核弹预警  
 │   │   └── smart\_money\_tools.py         \# 🌟 \[Task 3.2\] 新增港股经纪牌跟踪  
 │   └── execution/  
 │       ├── risk\_pipeline.py             \# 🔄 \[Task 4.2\] 新增预授权资金锁与 50% 刹车  
 │       └── smart\_order\_router.py        \# 🌟 \[Task 3.1\] 智能订单发单/撤单状态机 (SOR)

## **📅 执行路径与攻坚里程碑 (Milestones)**

📌 **Milestone 1: 终极风控与权利交接 (Task 1.1, 1.2, 4.1, 4.2)**

* *目标*: 先夯实防线，再放权给机器。实装大盘 50% 刹车、VIX 核弹预警，并上线动态权重纪委。  
* *完工标志*: 探员每日根据 PnL 被自动打分，权重浮动记录在案。

📌 **Milestone 2: 微观降维打击 (Task 3.1, 3.2)**

* *目标*: 实装 SOR 路由引擎与 HK Broker 席位追踪。  
* *完工标志*: 彻底告别被动吃单；探员能够在日志中准确报告“盘口买一惊现高盛吸筹”。

📌 **Milestone 3: 航向深海 (Task 2.1, 2.2)**

* *目标*: 接入 Crypto 测试网，打通 7x24 小时的数据与交易双向链路。  
* *完工标志*: 周末非交易时段，系统能正常接收 BTC 行情并生成实盘订单。

🚨 【最终愿景】：将 Quant Empire 打造为一个不仅能从海量数据中推理，更能从真实资金痛觉中自我进化的顶级掠食者。

[image1]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABUAAAAYCAYAAAAVibZIAAABPElEQVR4Xu2SvUrEQBSFA6KFaJkmRX4gEEmnAd/CWgt7ayvFJ7BetPQZBBsfwEJQwd40oqigrLAqa6Xrd9fMMl5nYmWXA4fJPV/unclPEHT6FyVJMsQPuI7j+Ib1zWIDfJ2m6RXrLe4bVpblDPUjvsP3+NWwsQgO8Qhf/ADf7EAYG1YO1mvYumYBJ1lthp472JownYvIP3U2EXCxGfrsYJKPqqqa1owNN3Q2UVEU86bZzqn3sixblpwBCzaj3rZrpzxDB4bx3lYUe7drp/RQ+eLmkZuTblr3noRhOGdqr+yheZ6HXB8rti/XURTNssGZYa2yh7I+Odj4z2Ad2qxVZiiuKaccrI8v5aQ2a5UZyqMd+Rg+1axVNHxIo85F5C8+1iqaal+jfBjYjs7/FI27NC7pXMQ/uqWzTp1+6wt3dWy3XxoqBgAAAABJRU5ErkJggg==>

[image2]: <data:image/png;base64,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>

[image3]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEgAAAAYCAYAAABZY7uwAAADAElEQVR4Xu2WTYhNYRjH7yQfIZnF7dZ1733vrVvqpqRLStiYkAUpC6QslI3IQqSmZjUWshhl1rKZhbAjTZE0KMmwGCMkkY+iJgYxDP7POc85nnnue86957jMwvurp3Pe///9ep7zmck4HA7HNGOM+Yx4jXhcKpWe4/hReO8Rz8hDvEC8E94o4i3iJeIVYjzwpgPsva61VqhWqwswtqb1KSC584ifiGGLd4q8crm80uL18rg9aHZo/1+Ata/xHrYa/2Lf0H1soCjrOK9BHL/wHPt0Pw903sYdGgpULBY3k6d1AvqE1toBrupsrdnA+h8oOaU9QfyQmgb57kefO1JDoc5ywW5L3aNSqSzlAjU8JqzTwIVSxyJdiCNS+1OwzirEJOKC9mzw3gaUdoh0qWmM/3qgsU+FPCPIVWg++Xx+rs1E+wTuoDWk47hceY0TpaRWq82iTeMi9GkvClyc1bQHHI8p3XsacNwrdQnW2cj50qshxFaDEJtp+IVNOibdLj0UbIlspwF3bg5zj9HHIZfLzdN+HBjTw4U4rPQuzqVf6s0IXiWI79rz0AXC+QiKMkd43cK7FJynhTaCuJVJ+XI3vz8eB6WOoq9lfVDqzTD+o015VrTnwaZXIFyFTpxflR4WPEPn/Dg8CLyEdGDsEBVHG0nBHP1xBTJ+8VuGxiDvXVoPkQXCcczijfJ5qi8Xxm3ieY5rLw30yNN8OB5V+oYk62Sz2flB3rHwpF4h6vX6TIv3FTGkv2ZJwRVez/Mt014SMM9imgf7OSl1tHezvkPqEdAdTXdOZyCgfUV2COFNU+fLUR7ivvbSgnVOcyJbtNcqPP661NDuI11qUVA/emVoTbZDYHyLMoMCab0dYN5umhsFO6C9ZqAYj/S+0J5AfBKSd5dY+lG+dxE3OYYRb4z68QyB8VBPEsAJTPnfaDdYYydivFAoLNJeHJz8RTqnx82SQ0OBcD4SaJY4JweHwOjFv8AKrRPw7mntb4G1BhCTWo+D/oXobtL/RA6Hw+Fw/L/8AvIAFA7rPYG+AAAAAElFTkSuQmCC>

[image4]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEcAAAAXCAYAAABZPlLoAAADNElEQVR4Xu1XOWhUYRBOoiJe4MEayB5vk13dYKcrCKIGLMQTLBREUNGkSCGCCPYWWhi8GkXRJmIn8WgEDTYWgloIguJBQCSF4gFqzCWJ35j5l29n/7d5iQZE3gfD/vPNN/+bmXduTU2MGDFiTAxBELxV+9nY2LjOxh0QH7XclCOdTudQVMHyUSDNoOgVlhdks9kWy6VSqVmWQ/4ArUdhrzne1NSUAfcJ+81nfqoxXYrJZDI38XtA13utyAfoDmkjrVjvlLMOuo41Grc2who0fAxcG+WcxMDxE7xU/TA052TNeRZlB/4bkAOisW0e7gRzFtCcssUiZ4fltLkuWA8avCVXKMdV0wt+rfOha5aBGU3VwdTkcrnFEPXDum1sMsA+Hb6DakMVPCNMo3wr+xz3AZr7GOxW52Mw7eA2U7zbd3t6gXt2IRI+wg7a2ESA/CFf8WGNM8I0yn9hn+M+4KpZCV2n87F+59boNY/BvHJ+ZCBpvxwcUz9jY1FQpcERH8/Q3P4QvpSr61r8vtDYZ5KXIDEMYgl+29DXI+ZZN2Fgg/WyCTa9bWPVYBshflD5aTbmoLlfQ/iy4cB+OF+eOfCHnE+QF0MnTvQeR8B/LFcVixoaGmazHxnyKpZi5M1hYz7YRoj/PZxCoTDPxhw0N8pwKm59ieNEXrS8BXRP3Rr6rO59HPaQdZGBh3YayX2w5zZmYRsZj2eoZjiEj5I7nkY+CxzqWC9vNlwARyk+PrDBDdg9y4cB2l5fkRGL92qU72EfJ32fR1OR64DYadgR8rdYPT+XqkGm+gQ2iK/IpTZYDbgNN8hB8/n8TOa1+D7mLBAfsAUnEom5OowW0onfzjrd3zuc+vr6OYh9Zw75h60e/gf2KxCMnfn32T/4pNZCzzu/WCzO0Ia2k+aq6q45DvFdWnDpoQ3/im0CurvsC0SD22KZ5QXB2NdzreFW877y9wP+ddaUgAOetYVNFthroxZbFD8Ye169YQ38S6q5YHj5o/iNfNGsMZpnsC4d+nLdv4M1DuAv89uKIXuj1lW6fpBMJheVCXD5JyBoLiP/E6Dh3bBNlmcgfgc2jAEusLEYMWLEiPEP4Bdm6CCepMXN2QAAAABJRU5ErkJggg==>