🧠 赛博华尔街：动态多智能体议会制架构设计 (v0.6)
1. 架构核心思想：从“静态会诊”到“动态作战室”
在真实的顶级对冲基金（如文艺复兴、Citadel）中，并非所有分析师都会参与每一次交易决策。当大盘平稳时，量价交易员主导；当美联储加息时，宏观经济学家接管；当财报发布时，基本面研究员上阵。

我们的系统将设立 1名幕僚长（调度器） + 10名垂直领域专家（执行层） + 1名首席投资官（裁决层）。系统基于当前市场特征，动态组建 3~5 人的“临时特遣队”进行并发辩论，最终由 CIO 拍板。

2. 🏛️ 虚拟交易楼：角色设定字典 (Agent Roster)
我们将数字人拆分为四大阵营，总计 12 种独立人格。每个角色都有极其狭窄的视野和极端的性格偏好。

⚔️ 阵营一：技术面刺客 (Technical Analysts)
🕵️‍♂️ 探员 A1 [趋势追踪狂 - Trend Follower]

视界：只看 MA、EMA、MACD 多空排列。

性格：绝对的右侧交易者。只要趋势向上，即使涨上天也喊 BUY；跌破均线立刻喊 SELL。

🧙‍♂️ 探员 A2 [均值回归师 - Mean Reversion]

视界：只看 RSI、KDJ、布林带 (BOLL) 边缘。

性格：极度悲观的左侧交易者。专门挑刺，RSI 过高立刻喊空，跌出布林带下轨疯狂喊抄底。

🦅 探员 A3 [动量/突破狙击手 - Breakout Sniper]

视界：只看成交量激增 (Volume Surge)、真实波动率 (ATR)、关键阻力/支撑位突破。

性格：静如处子，动如脱兔。没波动时建议 HOLD，一旦放量突破，极度兴奋喊 BUY。

🕸️ 探员 A4 [形态识别专家 - Pattern Reader]

视界：K线形态组合（如早晨之星、乌云盖顶、双底/双顶）。

性格：刻板的学院派。只寻找经典的图形反转信号。

📰 阵营二：基本面与宏观学者 (Fundamental & Macro)
🧑‍🏫 探员 B1 [宏观经济学家 - Macro Economist]

视界：大盘指数 (如 SPY/QQQ/恒指)、VIX 恐慌指数、美债收益率、非农/CPI 事件。

性格：顾全大局。当 VIX 飙升或大盘暴跌时，无视个股技术面，强行拉响防空警报。

📣 探员 B2 [新闻情绪嗅探犬 - Sentiment Hound]

视界：AKShare/Finnhub 推送的实时个股新闻、财报超预期/不及预期公告。

性格：情绪化。只基于新闻字眼的积极/消极程度狂热鼓吹多空。

🧮 探员 B3 [价值估值师 - Value Investor]

视界：PE, PB, 股息率，盈利预测。

性格：巴菲特信徒。拒绝追高高估值股票，永远寻找低估值的安全边际。

🛡️ 阵营三：风险与防御特种兵 (Risk & Compliance)
🧛‍♂️ 探员 C1 [黑天鹅预言家 - Tail-Risk Prophet]

视界：极端的流动性枯竭、闪崩迹象、板块连坐崩盘。

性格：被害妄想症。不负责赚钱，只负责一票否决权（Veto）。

⚖️ 探员 C2 [水位/筹码精算师 - Position Sizer]

视界：当前 Portfolio 资金暴露度、个股历史最大回撤 (MDD)。

性格：绝对理智。评估当前我们这只票是不是买得太多了，提示仓位集中度风险。

👑 阵营四：统帅部 (The Boardroom)
🤖 议长 0 [幕僚长/调度路由器 - Chief of Staff]

职责：非 LLM 实体（为了速度，基于 Python 规则引擎）。一秒内扫描 FeatureEngine 传来的数据，决定唤醒哪几个探员。

🧠 议长 1 [海马体管理员 - Memory Keeper]

职责：负责去向量数据库检索历史相似场景（RAG），生成“前车之鉴”报告。

🧑‍⚖️ 议长 2 [首席投资官 - Global CIO]

职责：综合被唤醒的 3~5 名探员的陈词、海马体的历史教训，进行高维逻辑博弈，输出最终的 JSON 指令。

3. 🔀 动态调度与按需唤醒机制 (Dynamic Routing)
如果每 5 分钟让 10 个 LLM 一起思考，不仅 API 额度瞬间爆炸，而且会导致“噪音过载”。幕僚长 (Chief of Staff) 的作用就是动态裁员。

【唤醒规则矩阵示例】

常规震荡市 (无新闻，波动小)：

唤醒：[趋势追踪狂, 均值回归师]

说明：日常巡逻，判断是顺势买还是逆势防守。

爆量异动市 (Volume 比平时放大 300%)：

唤醒：[突破狙击手, 均值回归师, 趋势追踪狂]

说明：捕捉突破真伪。

大新闻发布/财报日 (检测到 Event 包含该股票新闻)：

唤醒：[新闻情绪嗅探犬, 突破狙击手, 价值估值师]

说明：基本面主导，技术面辅助确认市场资金是否买账。

大盘雪崩/VIX 飙升：

唤醒：[宏观经济学家, 黑天鹅预言家, 趋势追踪狂]

说明：启动防空警报模式，优先考虑斩仓。

4. ⚙️ 系统工作流 (Workflow)
代码段
graph TD
    A[Tick/K-Line Data] --> B(Feature Engine 特征提取)
    B --> C{幕僚长: 规则路由引擎}
    
    C -- 触发突破规则 --> D1[突破狙击手 Agent]
    C -- 触发超买规则 --> D2[均值回归师 Agent]
    C -- 触发常态规则 --> D3[趋势追踪狂 Agent]
    C -- 触发新闻规则 --> D4[情绪嗅探犬 Agent]
    
    B --> E[海马体管理员 Agent: RAG 检索]
    
    D1 -. 并发执行 (asyncio.gather) .-> F
    D2 -. 并发执行 .-> F
    D3 -. 并发执行 .-> F
    D4 -. 并发执行 .-> F
    E -. 并发执行 .-> F
    
    F[专家研报汇总池] --> G(CIO 首席投资官 Agent)
    G --> H[最终 JSON 决策输出 -> 发往风控管线]
5. 💻 核心代码重构方案 (伪代码预览)
为了实现动态加载，我们需要把 Agent 封装成独立的类或函数，并通过注册表按需拉起。

Python
class AIAgentStrategy(BaseComponent):
    
    async def _call_llm(self, symbol: str, features: Dict[str, Any]) -> Dict[str, Any]:
        # 1. 幕僚长判定 (Rule-based，毫秒级)
        active_agents = self._chief_of_staff_routing(symbol, features)
        
        # 2. 准备并发任务列表
        tasks = []
        for agent_func in active_agents:
            tasks.append(agent_func(symbol, features))
            
        # 加入海马体检索 (非 LLM 生成，仅检索引擎)
        tasks.append(self._retrieve_past_lessons(symbol, json.dumps(features)))
        
        # 3. 💥 并发执行所有被选中的专家 (耗时取决于最慢的一个，通常 1.5s)
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # 4. 汇总报告
        memory_prompt = results.pop() # 最后一个是海马体记忆
        reports_dict = {
            agent.__name__: result for agent, result in zip(active_agents, results)
        }
        
        # 5. CIO 裁决
        return await self._ask_cio_judge(symbol, reports_dict, memory_prompt)

    def _chief_of_staff_routing(self, symbol: str, features: dict) -> list:
        """幕僚长路由逻辑：基于阈值动态挑选专家"""
        selected = [self._ask_trend_follower] # 趋势必带
        
        if features.get('RSI_14', 50) > 65 or features.get('RSI_14', 50) < 35:
            selected.append(self._ask_mean_reversion)
            
        if features.get('Volume_Surge_Ratio', 1.0) > 2.0:
            selected.append(self._ask_breakout_sniper)
            
        # 如果有最新新闻缓存
        if self._has_recent_news(symbol):
            selected.append(self._ask_sentiment_hound)
            
        return selected
6. 🏆 方案优势与降维打击点
消灭幻觉 (Hallucination Mitigation)：大模型在一个巨大的 Prompt 里既看多又看空，极易丧失逻辑连贯性。角色分离迫使大模型在某一次调用中**“保持人设，绝对专注”**，生成的论点深度和锐度将提升几个数量级。

极度省钱 (Cost Efficiency)：依靠 _chief_of_staff_routing 幕僚长机制，虽然系统内置了 10+ 个专家，但每次 K 线跳动平均只唤醒 2-3 个专家。加上之前的 Context Caching，成本完全可控。

可解释性爆表 (XAI)：当你在可视化大屏上看复盘时，你看到的不再是“AI 决定买入”，而是：“突破狙击手以 90% 置信度强烈建议买入，均值回归师提出警告但被 CIO 驳回。” 交易逻辑如人类会议般清晰。

---

## 🏛️ 核心架构抽象设计 (The Swarm Architecture)
为了保证极高的灵活性，我们将摒弃之前直接在 AIAgentStrategy 里写死 _ask_trend_follower 的做法，改为面向对象（OOP）的**“注册制多态架构”**。

### 1. 核心属性定义
每一个 Agent（数字人）都必须继承自 BaseAgent，并拥有以下核心基因：

- **base_weight (基础权重 0.0 - 1.0)**：CIO 在汇总意见时，给这个 Agent 报告分配的信任度。
- **temperature (情感度 0.0 - 1.0)**：
  - **0.0 - 0.1 (绝对严谨)**：毫无幻觉，像数学家一样只陈述数据事实。（适合：风控官、均值回归师）
  - **0.3 - 0.5 (理性推演)**：允许一定的逻辑外推。（适合：趋势交易员、宏观经济学家）
  - **0.7 - 0.9 (发散想象)**：极其敏感，容易“脑补”利好利空，捕捉模糊信号。（适合：新闻情绪嗅探犬、形态识别专家）
- **veto_power (一票否决权)**：布尔值。如果开启，一旦该 Agent 喊出 SELL/HOLD，CIO 必须强制执行。

### 2. 代码级架构骨架 (概念预览)
```python
from abc import ABC, abstractmethod

class BaseAgent(ABC):
    name: str
    temperature: float
    base_weight: float
    veto_power: bool = False

    @abstractmethod
    def should_wake_up(self, features: dict) -> bool:
        """幕僚长调用此方法：你今天需要参会吗？"""
        pass

    @abstractmethod
    async def analyze(self, symbol: str, features: dict) -> dict:
        """输出带权重的分析报告"""
        pass
```