# **🌌 Quant Empire \- 宏观市场状态机与自适应切换 (V5.0 升维白皮书)**

## **一、 需求背景与痛点分析 (The Why)**

### **1\. 痛点：策略衰减与环境错配 (Regime Decay)**

在量化交易中，没有任何一个固定参数的策略或提示词能穿越牛熊。

* **震荡市 (Chop)**：均值回归 (Mean Reversion) 大放异彩，突破策略 (Breakout) 会遭遇连续假突破而被双边打脸。  
* **单边牛市 (Bull)**：突破策略和趋势跟随 (Trend Following) 吃尽红利，均值回归如果频繁因“超买”而做空或平仓，将踏空整段主升浪。  
* **当前系统局限**：目前的 AIAgentStrategy 和 KellySizer 使用的是**静态权重和静态乘数**（如固定 1/4 凯利），缺乏对系统性宏观水温的感知。

### **2\. 演进目标：从“单兵风控”到“全局气候感知”**

构建一个独立运行的 **宏观状态引擎 (Macro Regime Engine)**。它就像航母上的气象雷达，实时监测美股大盘 (SPY)、恐慌指数 (VIX)、美债收益率 (TNX) 等全局指标，将当前市场划分为离散的“状态 (Regimes)”。

下游的各个业务组件（特征引擎、AI 大脑、凯利分配器）根据当前的状态广播，**自动热切换**自身的运行参数。

## **二、 核心产品定义 (Product Definition)**

### **1\. 四大经典宏观状态 (The 4 Regimes)**

系统将输出以下四种互斥的宏观状态：

| 状态枚举 | 市场特征定义 | 核心指标表现 | 战术基调 |
| :---- | :---- | :---- | :---- |
| BULL\_TREND (高确信牛市) | 单边上涨，波动率低且稳定。 | SPY在MA20之上且斜率向上，VIX \< 15 | **全军突击**。重仓突破，无视轻微超买。 |
| VOLATILE\_CHOP (宽幅震荡市) | 缺乏明确方向，上蹿下跳。 | SPY反复穿越MA20，VIX 15\~25 | **游击战**。启用高频均值回归，低仓位快进快出。 |
| BEAR\_CRASH (熊市/崩盘) | 恐慌蔓延，流动性枯竭。 | SPY在MA50之下暴跌，VIX \> 30 且飙升 | **绝对防御**。冻结一切做多操作，允许对冲做空。 |
| MACRO\_TRANSITION (混沌转折期) | 趋势反转或重大宏观事件前夕。 | 股债双杀，或美债收益率极端倒挂 | **降杠杆观望**。缩减敞口，等待迷雾散去。 |

### **2\. 下游组件自适应联动矩阵 (Adaptation Matrix)**

当状态机广播状态改变时，下游组件自动执行以下重构：

* **AIAgentStrategy (CIO 大脑)**  
  * 在 BULL\_TREND：修改 System Prompt，禁止 CIO 因为 RSI \> 75 就轻易抛售，鼓励顺势拿利润。  
  * 在 VOLATILE\_CHOP：提高 MeanReversionAgent 的发言权重，降低 BreakoutSniperAgent 的权重。  
* **FeatureEngine (特征引擎)**  
  * 在震荡市：将动量 (Momentum) 和均线 (MA) 的计算窗口缩短（如 MA20 切换为 MA10），以提高灵敏度。  
* **KellyPositionSizer (资金分配引擎)**  
  * BULL\_TREND：kelly\_fraction\_multiplier \= 0.5 (半凯利)，max\_exposure\_pct \= 40%。  
  * VOLATILE\_CHOP：kelly\_fraction\_multiplier \= 0.15 (极简凯利)，max\_exposure\_pct \= 15%。  
  * BEAR\_CRASH：直接熔断买入，max\_exposure\_pct \= 0%。

## **三、 架构设计与流转机制 (Architecture)**

### **1\. 新增组件与事件总线契约**

我们在系统中引入一个新的后台级服务：MacroRegimeEngine。

**数据输入 (Inputs)**

* 利用 YFinanceMarketProvider，专门订阅三大宏观标的：US.SPY (标普500), US.^VIX (恐慌指数), US.^TNX (十年期美债)。

**领域事件 (Domain Events)**

定义一个新的总线事件，一旦状态发生漂移即全网广播：

@dataclass  
class MacroRegimeChangeEvent(BaseEvent):  
    old\_regime: str  
    new\_regime: str  
    vix\_level: float  
    spy\_trend: str  
    rationale: str  \# 状态切换的数学或大模型逻辑解释

### **2\. 状态判定算法 (Hybrid Engine)**

为了兼顾延迟与智能化，我们采用 **双轨判定模型 (Hybrid Model)**：

* **轨道一：数学与统计规则 (毫秒级基座)**  
  * 如果 VIX \> 30 且 SPY.MA5 \< SPY.MA20 ➔ 瞬间触发 BEAR\_CRASH。  
* **轨道二：大模型宏观感知 (低频异步校验)**  
  * 每隔 4 小时，MacroRegimeEngine 收集最新的美联储决议、CPI数据（通过 NewsProvider）。  
  * 调用 DeepSeek 询问：“综合当前的技术阈值与宏观新闻，当前处于哪个 Regime？”

### **3\. 数据流向图 (Data Flow)**

graph TD  
    A\[YFinance: SPY/VIX Tick\] \--\> B(MacroRegimeEngine)  
    N\[Finnhub: Macro News\] \--\> B  
      
    B \-- 计算阈值 & LLM分析 \--\> C{判定 Regime 是否改变?}  
    C \-- Yes \--\> D((EventBus: MacroRegimeChangeEvent))  
      
    D \--\> E\[AIAgentStrategy\]  
    E \-.-\> E1(调整 CIO Prompt)  
    E \-.-\> E2(调整 探员权重)  
      
    D \--\> F\[KellyPositionSizer\]  
    F \-.-\> F1(动态调整凯利乘数)  
    F \-.-\> F2(动态调整敞口上限)

## **四、 架构设计深度优化 (Architecture Optimization Principles)**

为了保证系统具备支撑千万级资金的安全基座与拓展能力，MacroRegimeEngine 的底层设计将严守以下四大软件工程戒律：

### **4.1 极致的高内聚与低耦合 (High Cohesion & Low Coupling)**

* **职责边界绝不越权 (单一职责原则 SRP)**：MacroRegimeEngine 的唯一使命就是“得出当前是哪个状态”。它**绝对不**去关心、也不计算“现在该买多少仓位”或“现在该怎么交易”。  
* **全域解耦 (事件驱动 EDA)**：宏观引擎绝不会直接引用 KellySizer 或 AIAgentStrategy。它只负责向 EventBus 盲抛 MacroRegimeChangeEvent。下游组件按需监听，这就意味着，即使未来重构甚至删除了 KellySizer，宏观引擎一行代码都不需要改，真正做到物理级隔离。

### **4.2 接口抽象与高度可扩展性 (High Extensibility)**

* **评判器插件化 (Strategy Pattern)**：状态机的计算内核不使用面条式的 if-else 代码，而是定义标准的 IRegimeEvaluator 接口。  
  * VixThresholdEvaluator(IRegimeEvaluator)  
  * SpyTrendEvaluator(IRegimeEvaluator)  
  * LLMMacroEvaluator(IRegimeEvaluator)  
    未来想要加入“恐慌贪婪指数”或者“HMM 隐马尔可夫模型”，只需新建一个 Evaluator 挂载到容器中即可，符合开闭原则 (Open-Closed Principle)。  
* **状态枚举的向前兼容**：所有的下游组件必须实现 Unknown/Default Regime 的容错逻辑。未来若新增细分状态如 STAGFLATION (滞胀)，即使下游老组件尚未适配，也能安全降级到默认防守态。

### **4.3 灵活性与运行时自适应 (Ultimate Flexibility)**

* **配置驱动 (Configuration-Driven)**：区分状态的阈值界限（如 VIX 大于 25 还是 30 算高波）将剥离硬编码，全部从 config.yaml 中通过 SystemContext 动态读取，实现免停机调参。  
* **双核平滑降级 (Graceful Degradation)**：当外部条件恶劣导致“大模型感知层(轨道二)”超时或报错时，系统会自动切断 LLM 请求并退化到“数学法则(轨道一)”，保证在 API 离线的极端情况下，宏观雷达依然保持扫描。

## **五、 落地实施路线图 (Roadmap)**

此需求将分四个 Sprint 阶段进行敏捷落地：

### **Phase 1: 宏观数据基建与接口定义 (Infrastructure)**

1. 扩展 config.yaml，强制订阅 ^VIX, SPY。  
2. 制定 IRegimeEvaluator 抽象接口与 MacroRegimeChangeEvent 事件模型。

### **Phase 2: 状态机核心实装 (Engine Core)**

1. 编写 src/plugins/strategies/macro\_regime\_engine.py，实现微内核组装。  
2. 实现基础的数学阈值 Evaluator，完成高内聚的状态产出逻辑。

### **Phase 3: 资金管线降维适配 (Sizer Adaptation)**

1. KellyPositionSizer 订阅宏观事件。  
2. 实现凯利乘数 kelly\_fraction\_multiplier 的动态缩放映射。

### **Phase 4: 大脑逻辑强化与 UI 呈现 (AI & Dashboard)**

1. AIAgentStrategy 接管状态事件，将其作为最高级 System Prompt 注入 CIO 大脑的每一次决断前置语境。  
2. 在前端控制台点亮实时宏观天气灯（如：☀️ 牛市顺风 / 🌪️ 崩盘预警）。