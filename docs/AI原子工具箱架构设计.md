# **🛠️ Quant Empire V5.3+ \- AI 原子工具箱与异构探员网络架构设计**

## **一、 需求背景与核心痛点 (The Why)**

### **1\. 当前局限：被动式推演 (Passive Inference)**

目前的专家委员会（如 TrendFollower, MeanReversion）是被动的。它们只能看到 FeatureEngine 预先算好的定量指标（如 RSI, MACD）或由 Finnhub 盲推的新闻。

**痛点**：当遇到复杂基本面事件（如发财报、美联储非农数据公布）时，大模型会因为缺乏深度数据支撑而产生“幻觉”，或者给出模棱两可的保守建议。

### **2\. 演进目标：主动式投研与全息市场感知 (Active Research & Holographic Perception)**

引入大模型的 **Function Calling (函数调用)** 能力，为 Agent 配备 Toolbox。

需要突破单一标的观测的局限性，让 Agent 主动向全网搜索信息、**读取本地私有知识库（研报）**、**追踪聪明钱（内幕交易/期权大单）**、**感知跨市场共振（股/债/汇/加密）**，并在重大事件后进行 **1\~3 天的跨周期状态追踪**。

## **二、 架构演进与数据流 (Architecture)**

我们将采用标准 **ReAct (Reason \+ Act)** 架构，并叠加 **Stateful (有状态)** 追踪机制。

### **1\. 核心基建：Tool Registry (工具注册表)**

在 src/core/ 下新增 ToolRegistry，将 Python 函数包装为符合 OpenAI/DeepSeek API 格式的 JSON Schema。内置 TTL 缓存与故障降级（兜底）机制。

### **2\. 执行流转 (Execution Flow)**

1. **Thought**: 智能体基于特征引擎的输入发现信息不足，或被财报/宏观事件总线（EventBus）唤醒。  
2. **Act**: 调用工具（如 read\_local\_report(symbol), get\_options\_flow(symbol)）。  
3. **Observe**: 拦截器执行本地代码，解析物理数据，将结果安全返回给探员。  
4. **Loop/Suspend**: 探员给出决策，或向调度引擎 (TaskScheduler) 注册“唤醒闹钟”挂起。

## **三、 扩充后的子任务分解清单 (WBS)**

### **3.1 基础设施：Function Calling 与状态挂起引擎 \[🟢 已实现\]**

* **封装通用调用逻辑**：防抖、TTL 缓存、防 API 崩溃兜底。  
* **状态持久化与延时唤醒**：允许探员跨越数天追踪财报发酵。

### **3.2 弹药库：全息感知原子工具 (Core Tools)**

#### **第一梯队：核心投研与宏观感知 \[🟢 已实现\]**

* **深度投研类 (Deep Research)**  
  * 📚 LocalResearchTool: 扫描解析本地目录中的 PDF/Markdown 研报。  
  * 📊 EarningsConsensusTool: 获取华尔街对 EPS/营收的预期差 (Beat/Miss)。  
* **聪明钱追踪类 (Smart Money)**  
  * 🎲 OptionsOddsTool: 提取期权链 IV 偏差，反推华尔街真金白银押注方向。  
  * 🕵️ InsiderTradingTool: 追踪高管与政客的异常买卖行为。  
* **跨市场联动类 (Cross-Asset)**  
  * 🌍 MacroResonanceTool: 提取 DXY、US10Y、BTC 异动，提供流动性参考。  
* **叙事发掘类 (Narrative)**  
  * 🌐 WebSearchTool: 接入搜索引擎，抓取最新市场新闻与论坛情绪。  
  * 🔥 SectorHeatmapTool: 获取板块资金净流入排行，判断攻防轮动。

#### **第二梯队：高阶量化 Alpha 捕获 \[🚀 尚未实现 / Planned\]**

* **微观交易结构与暗池 (Microstructure & Dark Pools)**  
  * 🕳️ DarkPoolPrintsTool: 查询场外暗池与大宗交易密集成交区，探测机构“铁底”。  
  * ⚖️ OrderBookImbalanceTool: 拉取 LV2 买卖十档盘口失衡度，防御天量压盘。  
  * 🩳 ShortSqueezeScanner: 扫描做空比例、回补天数与融券费率，捕捉“散户逼空”。  
* **事件日历与硬核避险 (Macro Calendar & Event Risk)**  
  * 📅 EconomicCalendarTool: 扫描 CPI、非农等宏观日历，规避“掷硬币”式裸奔。  
  * 🎤 FedSpeakTracker: 专门追踪美联储关键官员讲话与鹰鸽态度。  
* **另类数据与极致情绪 (Alternative Data)**  
  * 🦍 RetailSentimentTool: 统计 Reddit (WSB)/StockTwits 上的特定表情符号热度。  
  * 🚢 SupplyChainCommodityTool: 实现上下游映射（如铜矿股自动查询 LME 铜现货价）。  
* **相对估值与同业对比 (Relative Valuation)**  
  * 👯 PeerComparisonTool: 自动拉取竞争对手（如同属芯片板块的 NVDA vs AMD）的动态 PE/PS 进行对比。

### **3.3 异构情报分析员实装 (Heterogeneous Agents)**

*标注说明：*

* \[📊 强依赖数据源\]：离开特定 API 数据无法运转，重数值与规则计算。  
* \[🧠 强依赖大模型\]：重度依赖 LLM 的自然语言理解、情感分析与模糊逻辑归纳。  
* \[⚖️ 双重强依赖\]：既需要硬核数值，又需要强大的文本阅读理解。

#### **现役探员阵列 \[🟢 已部分或全部实现\]**

* 🥷 **EarningsHacker (财报黑客)** \[⚖️ 双重强依赖\]  
  * **行为**：三段式生命周期，从期权押注、预期差到盘后消化连续追踪。  
  * **依赖剖析**：既强依赖 yfinance 的 EPS 预期差等硬数据，又极度依赖大模型去阅读晦涩的长篇研报和分析盘后市场情绪。  
* 🐺 **SmartMoneyTracker (聪明钱猎犬)** \[📊 强依赖数据源\]  
  * **行为**：结合内幕交易与期权 IV，侦测到资金逼空时有一票做多特权。*\[🚀 待增强：接入 ShortSqueezeScanner\]*  
  * **依赖剖析**：如果缺失了 SEC 高管交易披露数据或期权链波动率斜率数据，大模型完全无法凭空猜出主力资金动向。  
* 🌊 **NarrativeSurfer (叙事冲浪者)** \[🧠 强依赖大模型\]  
  * **行为**：通过板块热力图和网搜，为 CIO 提供当日“主线 Meta”。  
  * **依赖剖析**：搜索引擎返回的往往是碎片化、充满噪音的网页摘要。极度考验大模型的 NLP 推理能力来提炼出诸如“今天华尔街在炒作 AI 算力”的宏大叙事。  
* 🦉 **CrossAssetArbiter (跨市场共振预警机)** \[📊 强依赖数据源\]  
  * **行为**：一旦发现股债双杀或美元飙升，立刻拉响流动性枯竭警报，一票否决做多。  
  * **依赖剖析**：几乎是确定性的规则执行者。只要 US10Y 和 DXY 数据没传过来，探员就会因为无法判断水温而陷入瘫痪（VETO 恐慌）。  
* 🧛‍♂️ **BlackSwanProphet (黑天鹅预言家)** \[📊 强依赖数据源\]  
  * **行为**：监测极端跌幅与 VIX，并具备“数据 Bug 剔除”的清洗能力。  
  * **依赖剖析**：核心决策高度依赖底层 FeatureEngine 推送过来的波动率 (Volatility) 和动量 (Momentum) 数值特征。  
* 📣 **SentimentHound (情绪嗅探犬)** \[🧠 强依赖大模型\]  
  * **行为**：专门阅读和分析外部新闻事件，转化为结构化的多空极性 (\<HIGHLY\_BULLISH\> / )。  
  * **依赖剖析**：纯正的自然语言理解 (NLP) 任务。数据源只是提供新闻原文，只有依靠大模型强大的语境感知能力，才能精准判断新闻是利好还是利空。

#### **规划中的高阶探员 \[🚀 尚未实现 / Planned\]**

* 🎯 **ExecutionSniper (执行狙击手)** \[📊 强依赖数据源\]  
  * **触发条件**：它**不负责**判断多空方向，仅在 CIO 拍板决定 BUY/SELL 之后苏醒。  
  * **行为模式**：调用 OrderBookImbalanceTool (盘口失衡) 和 DarkPoolPrintsTool (暗池)。  
  * **核心输出**：将粗糙的市价单转化为极其精确的 LIMIT (限价) 或 TWAP 切片策略，极大减少滑点摩擦。  
  * **依赖剖析**：纯粹的微观结构交易者。如果没有毫秒级的 LV2 订单簿数据和暗池成交记录，它将毫无用武之地。

### **3.4 路由与协同机制升级 (Router Upgrade) \[🟢 已实现\]**

幕僚长（Router）及事件总线已升级为**事件 \+ 日历 \+ 资金流**三维驱动引擎，能在时空维度精准管理各类探员的休眠与唤醒。

## **四、 预期战力提升**

通过不断解锁第二梯队的高阶工具库（微观结构、宏观日历、另类数据），Quant Empire 将具备与 Citadel、Point72 等顶级对冲基金相媲美的分析视野：

不仅能看懂 **图表 (Technical)** 和 **基本面 (Fundamental)**，更能捕捉 **资金情绪 (Sentiment)**，并在 **微观盘口 (Microstructure)** 中实现刀刃级别的精确打击！