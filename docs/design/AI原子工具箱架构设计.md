# **🛠️ Quant Empire V5.3 \- AI 原子工具箱与异构探员网络架构设计**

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

在 src/core/ 下新增 ToolRegistry，将 Python 函数包装为符合 OpenAI/DeepSeek API 格式的 JSON Schema。

### **2\. 执行流转 (Execution Flow)**

1. **Thought**: 智能体基于特征引擎的输入发现信息不足，或被财报/宏观事件总线（EventBus）唤醒。  
2. **Act**: 调用工具（如 read\_local\_report(symbol), get\_options\_flow(symbol), get\_dxy\_index()）。  
3. **Observe**: 拦截器执行本地代码，解析 PDF 研报、拉取期权异动或跨市场指标，将结果返回给探员。  
4. **Loop/Suspend**: 探员给出今日决策，并向系统注册一个“明日唤醒闹钟”（挂起状态），用于执行诸如财报后 1\~3 天的持续跟踪。

## **三、 扩充后的子任务分解清单 (WBS)**

5.3.1 基础设施：Function Calling 与状态挂起引擎

* **任务 1**：封装通用的大模型工具调用逻辑（Multi-turn Tool Use）。  
* **任务 2**：开发**任务状态持久化与延时唤醒机制 (State Persistence & Scheduled Wake-up)**，允许探员注册未来 1\~3 天的追踪任务。  
* **产出**：src/core/agentic\_tools.py 与 src/core/task\_scheduler.py。

5.3.2 弹药库：全息感知原子工具开发 (Core Tool Implementations)

为探员锻造真正的“上帝视角武器”：

* **深度投研类 (Deep Research)**  
  * 📚 LocalResearchTool: 扫描系统固定目录（如 data/research\_reports/{symbol}/），自动解析本地 PDF/Markdown 格式的投行研报。  
  * 📊 EarningsConsensusTool: 获取华尔街对 EPS/营收的预期差 (Beat/Miss)。  
* **聪明钱追踪类 (Smart Money)**  
  * 🎲 OptionsOddsTool: 提取期权链数据，计算隐含波动率 (IV) 偏差和跨式期权 (Straddle) 定价，反推华尔街真金白银押注的涨跌幅。  
  * 🕵️ InsiderTradingTool: 接入 SEC Form 4 与国会交易披露接口，追踪高管与政客的异常买卖行为（如“佩洛西追踪器”）。  
* **跨市场联动类 (Cross-Asset)**  
  * 🌍 MacroResonanceTool: 一键提取当前 美元指数(DXY)、十年期美债收益率(US10Y)、黄金(GLD) 和 比特币(BTC) 的即时异动，提供流动性参考。  
* **叙事发掘类 (Narrative)**  
  * 🌐 WebSearchTool: 接入搜索引擎 API，抓取最新市场新闻与论坛（Reddit/X）情绪。  
  * 🔥 SectorHeatmapTool: 获取当日板块资金净流入排行，判断资金是在流入“防御性公用事业”还是“进攻性科技股”。

5.3.3 异构情报分析员实装 (Heterogeneous Agents) 🌟

基于上述武器，实装四大具备主动数据获取与推理能力的异构智能体：

* 🥷 **EarningsHacker (财报黑客 \- 三段式生命周期)**：  
  * *Phase 1 (前夜)*：调用 OptionsOddsTool 查明期权市场押注的波动率，结合 LocalResearchTool 的研报定调。  
  * *Phase 2 (瞬间)*：调用 EarningsConsensusTool 秒算预期差，解析管理层指引（Guidance）。  
  * *Phase 3 (追踪)*：挂起后连续 3 天唤醒，调用 WebSearchTool 分析市场“二次消化情绪”，在利好兑现暴跌时精准抄底。  
* 🐺 **SmartMoneyTracker (聪明钱追踪猎犬)**：  
  * *触发条件*：日常巡逻。  
  * *行为模式*：调用 InsiderTradingTool 和 OptionsOddsTool。如果发现某只股票技术面平平，但突然出现天量看涨期权买单 (Call Sweeps)，且高管在近期大举增持，则触发一票否决权（Override），直接越过技术面探员，向 CIO 提交带有“资金流逼空”逻辑的强烈买入报告。  
* 🌊 **NarrativeSurfer (市场叙事冲浪者)**：  
  * *触发条件*：开盘前 30 分钟。  
  * *行为模式*：调用 SectorHeatmapTool 和 WebSearchTool。它的任务是回答：“今天华尔街在炒什么？”是 AI 算力？GLP-1 减肥药？还是核电重开？它负责给 CIO 提供当日的“主线 Meta”，防止系统在非主线标的上浪费子弹。  
* 🦉 **CrossAssetArbiter (跨市场共振预警机)**：  
  * *触发条件*：宏观状态机发出预警，或大盘出现异动。  
  * *行为模式*：实时调用 MacroResonanceTool。如果发现纳斯达克在涨，但同时十年期美债收益率飙升、比特币闪崩，它将立刻识破这种“虚假繁荣”，向系统拉响流动性枯竭警报，对冲大跌风险。

5.3.4 路由与协同机制升级 (Router Upgrade)

* **任务**：幕僚长（Router）升级为**事件+日历+资金流**三维驱动引擎。系统启动时预加载当周财报日历，并在特定时间点精准唤醒对应的异构探员。

## **四、 预期战力提升**

完成 5.3 后，您的系统将具备与 Citadel 等顶级对冲基金相媲美的分析视野：

不仅能看懂 **图表 (Technical)**，还能算透 **财报赔率 (Fundamental/Options)**，更能追踪 **政客内幕 (Insider)**，并在 **跨市场共振 (Macro)** 中提前感知危机。这是一个真正在硅谷级别武装到牙齿的 AI 军团！



quant_system/
├── data/
│   └── research_reports/       <-- 存放 PDF/Markdown 研报的物理目录
│       ├── AAPL/
│       └── NVDA/
├── src/
│   ├── core/
│   │   └── agentic_tools.py    <-- 之前实现的基座 (ToolRegistry, BaseTool)
│   └── plugins/
│       └── tools/              <-- 🌟 新增：所有原子武器的存放地
│           ├── __init__.py
│           ├── deep_research.py   <-- 本地研报、财报预期差
│           ├── smart_money.py     <-- 期权赔率、内幕交易
│           ├── cross_asset.py     <-- 宏观共振
│           └── narrative.py       <-- 全网搜索、板块热力图