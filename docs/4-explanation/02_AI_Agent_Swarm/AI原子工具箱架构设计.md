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

## **三、 扩充后的子任务分解清单 (WBS) 与使用场景**

### **3.1 基础设施：Function Calling 与状态挂起引擎 \[🟢 已实现\]**

* **封装通用调用逻辑**：防抖、TTL 缓存、防 API 崩溃兜底。  
* **状态持久化与延时唤醒**：允许探员跨越数天追踪财报发酵。

### **3.2 弹药库：全息感知原子工具 (Core Tools)**

#### **第一梯队：核心投研与宏观感知 \[🟢 已实现\]**

* **深度投研类 (Deep Research)** \* 📚 LocalResearchTool: 扫描解析本地目录中的 PDF/Markdown 研报。  
  * 📊 EarningsConsensusTool: 获取华尔街对 EPS/营收的预期差 (Beat/Miss)。  
* **聪明钱追踪类 (Smart Money)** \* 🎲 OptionsOddsTool: 提取期权链 IV 偏差，反推华尔街真金白银押注方向。  
  * 🕵️ InsiderTradingTool: 追踪高管与政客的异常买卖行为。  
* **跨市场联动类 (Cross-Asset)** \* 🌍 MacroResonanceTool: 提取 DXY、US10Y、BTC 异动，提供流动性参考。  
* **叙事发掘类 (Narrative)** \* 🌐 WebSearchTool: 接入搜索引擎，抓取最新市场新闻与论坛情绪。  
  * 🔥 SectorHeatmapTool: 获取板块资金净流入排行，判断攻防轮动。

#### **第二梯队：高阶量化 Alpha 捕获 \[🚀 规划中 / 实战急需\]**

* **微观交易结构与暗池 (Microstructure & Dark Pools)** \* ⚖️ OrderBookImbalanceTool: 盘口失衡探测器。  
  * **使用场景**：当 AI 发现 RSI 极度超卖准备抄底接飞刀时，下单前调用此工具扫描 LV2 订单簿。若上方存在百万股天量压盘，判定为诱多，立即终止 BUY 协议，极大减少滑点摩擦。  
  * 🩳 ShortSqueezeScanner: 散户逼空扫描仪。  
    * **使用场景**：当探测到某标的成交量激增数倍且期权 IV 飙升，但并未发现内部高管买入时。调用此工具查看空头持仓比（Short Interest）。若极高，则判定为“空头踩踏逼空”，指导 AI 果断追入，消除 AI 认知幻觉。  
* **事件日历与硬核避险 (Macro Calendar & Event Risk)** \* 📅 EconomicCalendarTool: 宏观日历避险器。  
  * **使用场景**：在美联储 FOMC 决议、非农（NFP）公布前 12 小时自动预警。防止 AI 在重大数据公布的瞬间因流动性剧震（如美债收益率瞬间飙升）而引发错误止损或接盘。

### **3.3 异构情报分析员实装 (Heterogeneous Agents)**

* 🥷 **EarningsHacker (财报黑客)** \[⚖️ 双重强依赖\]：三段式生命周期，从期权押注、预期差到盘后消化连续追踪。  
* 🐺 **SmartMoneyTracker (聪明钱猎犬)** \[📊 强依赖数据源\]：结合内幕交易与期权 IV 侦测资金动向。  
* 🌊 **NarrativeSurfer (叙事冲浪者)** \[🧠 强依赖大模型\]：通过板块热力图和网搜，提炼宏大叙事。  
* 🦉 **CrossAssetArbiter (跨市场共振预警机)** \[📊 强依赖数据源\]：监测股债双杀或美元飙升，掌控流动性一票否决权。

## **四、 实战进阶概念与系统防御机制 (Combat Tuning & Alignment)**

在真实的高频/中频交易日志中，大模型探员会展现出超越预期的复杂行为。系统设计了多重物理与逻辑防御机制来规范其决策：

### **1\. 认知与对齐撕裂 (Alignment Clash)**

* **概念定义**：大模型在处理冲突数据时，出现的“自然语言推理（Rationale）”与“结构化输出（JSON Action）”不一致的现象。例如：文本分析写着“缺乏内部人买入，建议 HOLD”，但最终 JSON 却因为贪婪算法输出了 "action": "BUY"。  
* **解决场景**：在 Prompt Engineering 中必须加入\*\*“致命约束（Fatal Constraint）”\*\*。例如明确规定：“若 API 返回空列表，JSON 字段绝对不可输出 BUY，违规将受到严厉惩罚”。

### **2\. 流动性一票否决权 (Macro VETO)**

* **概念定义**：微观技术指标服从于宏观流动性环境的最高安全协议。  
* **使用场景**：某科技股 RSI 跌至 25（极度超卖），趋势探员强烈建议 BUY。但此时 CrossAssetArbiter 探测到十年期美债收益率（US10Y）单日飙升超 1.0%。系统将判定宏观流动性正在急剧收紧，此超卖属于“流动性陷阱/接飞刀”，强行将 AI 置信度拉满并覆写指令为 HOLD。

### **3\. 动态风控发射阈值 (Dynamic Risk Threshold)**

* **概念定义**：系统根据大盘气候（Macro Regime）动态调节 AI 下单所需的最低自信心（Confidence）。  
* **使用场景**：在牛市（BULL\_TREND）中，AI 给出 60% 的信心即可触发买入。但在剧烈震荡市（VOLATILE\_CHOP）中，发射阈值被硬性提高至 70%。若 AI 仅给出 65% 的 BUY 决策，将触发 \[大脑静默拦截\]，阻止垃圾时间内的无效交易摩擦。

### **4\. 物理内务拦截 (Internal Audit Interception)**

* **概念定义**：资金与仓位管理底线，剥夺 AI 的无限加仓权。  
* **使用场景**：即使 AI 置信度达到 90% 且宏观环境完美，但只要 MemoryPortfolio 结算发现该股票已达到预设的目标上限仓位（如 800 股），系统将触发 \[内务拦截\] 直接阻断 BUY 信号，彻底防止单票满仓爆仓风险。