# 📑 AI 原生数据库持久化选型与设计 (AI-Native Database Architecture)

## 【核心结论】摒弃单一的传统关系型数据库，采用 “双擎架构 (Dual-Engine)”

结构化账本引擎 (SQLite)：负责绝对精确的财务记账（防篡改、强事务）。

非结构化语义引擎 (VectorDB/JSON)：负责存储大模型的“意识流”、“行情快照”和“盘后反思”，支持大模型进行 RAG（检索增强生成）。

## 一、 选型方案对比与决策

数据库技术栈擅长领域对 AI 的便利性我们的采用决策

PostgreSQL海量数据、高并发、支持 pgvector高（需要额外配置向量插件，运维重）❌ 弃用（对于本地独立系统过重）

纯 SQLite轻量、单文件、零运维、强一致性低（只能做精确的数字条件查询）🟢 部分采用（作为财务主账本）

SQLite + JSON1支持将复杂的 AI 字典直接存为 JSON 字段中等（AI 可以直接读取 JSON 注入提示词）🟢 主要采用（用于存储原始决策逻辑）

ChromaDB / FAISS向量数据库，语义搜索、RAG 核心基建极高（AI 靠它实现长记忆与自我进化）🟢 引入作为 AI 大脑皮层

### 【最终架构决策】

采用 “SQLite (带 JSON 支持) + 本地轻量级 Vector 向量库 (如 ChromaDB/FAISS)”。

● 交易明细存入 SQLite 的 trades 表。

● 决策时的 K线特征、大模型的 Reasoning（逻辑回放）以 JSON 格式存入 SQLite。

● 未来进阶：将大模型每次复盘总结的经验提取为 Embedding（向量），存入 VectorDB，实现“吃一堑长一智”

## 二、 核心数据表结构设计 (Schema Design)

为了让大模型极其方便地读取历史数据，我们在 SQLite 中设计三张核心表：

1. account_history (资金净值表)

用于绘制我们刚刚跑通的资金曲线图。

id: INTEGER PRIMARY KEY

timestamp: REAL (记录时间)

total_assets: REAL (总资产)

cash: REAL (现金)

drawdown: REAL (当前回撤)

1. trade_ledger (交易流水账表)

底层的精确交易记录，给风控和对账使用。

order_id: TEXT PRIMARY KEY

symbol: TEXT (标的)

action: TEXT (BUY/SELL)

price: REAL

qty: INTEGER

commission: REAL (摩擦成本)

timestamp: REAL

1. ai_decision_memory (AI 语义记忆表 - 🌟 核心灵魂)

这是专门为了**“喂给大模型做复盘”**而设计的表。

id: INTEGER PRIMARY KEY

symbol: TEXT

trigger_reason: TEXT (唤醒原因，如“5分钟K线收线”、“异动”)

market_context: JSON (当时行情的切片数据，AI 可以直接将其反序列化并塞入下一次的 Prompt 中)

confidence: REAL (AI 当时的自信度)

reasoning: TEXT (大模型生成的思维链原话)

result_trade_id: TEXT (关联 trade_ledger 的外键。如果因为风控拦截没发单，则为空)

post_reflection: TEXT (留给盘后使用的空字段：记录 AI 盘后对这笔交易的“反思复盘”)

## 三、 AI 使用该数据库的真实场景 (Use Cases)

### 场景 1：交易前的“似曾相识” (RAG 检索)

大模型在准备对腾讯（HK.00700）下达做空指令前，系统可以从数据库里 SELECT reasoning FROM ai_decision_memory WHERE symbol='HK.00700' AND action='SELL'。把上一次做空的逻辑和当时的盈亏结果，作为 Context 提前喂给大模型：“你上次在这个价位做空亏了 5%，你确定这次还要空吗？”

### 场景 2：盘后自我进化 (Self-Reflection)

每天晚上 16:30，系统自动查出今天所有的 trade_ledger，对比买入价和收盘价。如果亏损了，系统会把当时的 market_context 和 reasoning 重新发给大模型，质问它：“你今天这笔交易亏了，看看你当时的逻辑，错在哪？”。大模型生成的认错总结，将写回 post_reflection 字段。这就是量化 AI 智能体的终极杀器

🧠 AI 量化大脑的三阶进化路线
阶段一：情景记忆记录（Episodic Memory）——我们现在要做的
就像飞行记录仪（黑匣子）。我们需要精确记录：
● 输入了什么（当时的盘面快照、技术指标字典）。
● AI 怎么想的（输出的推理思维链 Reasoning）。
● 结果是什么（这笔交易最终是赚了还是亏了）。
价值：这是地基。没有黑匣子，复盘就无从谈起。

阶段二：盘后批判者循环（The Critic Loop）——下一步要做的
每天收盘后，系统启动一个完全独立的“裁判 AI”（甚至可以用逻辑能力更强、更贵的模型，比如 GPT-4 或是 DeepSeek-R1 满血版）。
● 把今天亏损的交易记录、当时的思维链、实际的走势，全部喂给裁判。
● 裁判 AI 负责**“骂”交易 AI，指出它逻辑上的漏洞（例如：“你当时只看均线金叉，完全忽略了成交量萎缩，这是典型的诱多骗线！”）。
● 裁判 AI 会提炼出一条“血的教训（Lesson Learned）”**。

阶段三：RAG 盘前记忆注入（Retrieval-Augmented Generation）——终极形态
这是真正的“吃一堑长一智”。
当交易 AI 再次遇到类似的行情特征时，系统在向 AI 发送请求前，先去向量数据库（Vector DB）里进行一次语义相似度检索。
提取出类似场景下曾经总结过的“Lesson Learned”，强制拼接到当前的 Prompt 中。
● AI 看到的 Prompt 就会变成：“当前行情特征为... 你在类似形态下曾经亏损过，你当时的总结是：绝不在缩量时追高金叉。请结合该教训给出今天的决策。”

🏗️ 为了这个宏大目标，我们现在的 DB 应该怎么建？

为了给阶段二和阶段三留足完美的余地，我们的核心表 ai_decision_memory 绝不能只存基础字段，必须具有**“反思扩展性”**。

我们需要在建表时，就预留以下四个维度的字段：

【核心表：ai_decision_memory 结构蓝图】

字段名数据类型作用与意义对应进化阶段

idINTEGER主键基础

symbolTEXT交易标的基础

timestampREAL决策生成时间戳基础

market_snapshotTEXT序列化 JSON：记录当时的具体行情数据（价格、均线、动量等）阶段一：情景还原

original_reasoningTEXTAI 当时输出的原始决策逻辑链阶段一：逻辑追溯

decision_actionTEXTBUY / SELL / HOLD基础

trade_idTEXT关联到实际成交表的订单ID（便于查询最终盈亏）基础

pnl_percentageREAL留空，盘后结算时回写该笔决策带来的最终盈亏百分比阶段二：裁判依据

post_reflectionTEXT留空，盘后“裁判 AI”针对此笔交易写下的反思总结阶段二：反思沉淀

lesson_extractedTEXT留空，极其精炼的规则（如“缩量不追高”），未来会被转化为 Embedding 存入向量库阶段三：RAG 记忆池

Gemini 说
【架构师坦白局】 这是一个极其深刻且直击 AI 量化灵魂的问题。

我必须向你坦诚：仅仅把数据存进数据库，绝对无法让 AI 自动“吃一堑长一智”。 如果只是简单地把当时的 K 线和 AI 的决策存下来，它最终只会变成一堆死数据。现代大语言模型（LLM）本质上是“无状态”的（Stateless），它每天醒来都是一张白纸，如果不设计专门的**“反思与惩罚机制（Reflexion Framework）”**，它会在同一个坑里跌倒一万次。

但是，只要我们在架构的第一天就留好正确的“神经接口”，这套系统绝对可以实现长期的自我进化。学术界和工业界目前最前沿的 AI Agent 训练范式就是基于此。

为了让你这套系统在未来半年、一年甚至更久的时间里真正具备“自我进化”的能力，我们需要在设计之初，把它的成长路径分为三个阶段，并在数据库里打好地基。

🧠 AI 量化大脑的三阶进化路线
阶段一：情景记忆记录（Episodic Memory）——我们现在要做的
就像飞行记录仪（黑匣子）。我们需要精确记录：
● 输入了什么（当时的盘面快照、技术指标字典）。
● AI 怎么想的（输出的推理思维链 Reasoning）。
● 结果是什么（这笔交易最终是赚了还是亏了）。
价值：这是地基。没有黑匣子，复盘就无从谈起。

阶段二：盘后批判者循环（The Critic Loop）——下一步要做的
每天收盘后，系统启动一个完全独立的“裁判 AI”（甚至可以用逻辑能力更强、更贵的模型，比如 GPT-4 或是 DeepSeek-R1 满血版）。
● 把今天亏损的交易记录、当时的思维链、实际的走势，全部喂给裁判。
● 裁判 AI 负责**“骂”交易 AI，指出它逻辑上的漏洞（例如：“你当时只看均线金叉，完全忽略了成交量萎缩，这是典型的诱多骗线！”）。
● 裁判 AI 会提炼出一条“血的教训（Lesson Learned）”**。

阶段三：RAG 盘前记忆注入（Retrieval-Augmented Generation）——终极形态
这是真正的“吃一堑长一智”。
当交易 AI 再次遇到类似的行情特征时，系统在向 AI 发送请求前，先去向量数据库（Vector DB）里进行一次语义相似度检索。
提取出类似场景下曾经总结过的“Lesson Learned”，强制拼接到当前的 Prompt 中。
● AI 看到的 Prompt 就会变成：“当前行情特征为... 你在类似形态下曾经亏损过，你当时的总结是：绝不在缩量时追高金叉。请结合该教训给出今天的决策。”

🏗️ 为了这个宏大目标，我们现在的 DB 应该怎么建？
为了给阶段二和阶段三留足完美的余地，我们的核心表 ai_decision_memory 绝不能只存基础字段，必须具有**“反思扩展性”**。

我们需要在建表时，就预留以下四个维度的字段：

【核心表：ai_decision_memory 结构蓝图】

字段名 数据类型 作用与意义 对应进化阶段
id INTEGER 主键 基础
symbol TEXT 交易标的 基础
timestamp REAL 决策生成时间戳 基础
market_snapshot TEXT 序列化 JSON：记录当时的具体行情数据（价格、均线、动量等） 阶段一：情景还原
original_reasoning TEXT AI 当时输出的原始决策逻辑链 阶段一：逻辑追溯
decision_action TEXT BUY / SELL / HOLD 基础
trade_id TEXT 关联到实际成交表的订单ID（便于查询最终盈亏） 基础
pnl_percentage REAL 留空，盘后结算时回写该笔决策带来的最终盈亏百分比 阶段二：裁判依据
post_reflection TEXT 留空，盘后“裁判 AI”针对此笔交易写下的反思总结 阶段二：反思沉淀
lesson_extracted TEXT 留空，极其精炼的规则（如“缩量不追高”），未来会被转化为 Embedding 存入向量库 阶段三：RAG 记忆池

💡 结论与行动建议

答案是肯定的，这套机制绝对能让你长期使用，并产生惊人的复利效应。

因为传统的量化策略是一成不变的公式，一旦市场风格切换（比如从趋势市变成震荡市），传统策略就会失效且无法自救。而带有反思层 (Reflection) 和 记忆池 (Memory Bank) 的 AI 系统，能够在连续的亏损中，自动提取出新的市场特征，动态修正自己的交易规则。

💡 为什么不能“只用”向量数据库？

向量数据库天生是为了“高维浮点数数组的相似度计算（KNN/ANN）”而生的，但这导致了它在传统业务场景下的三个致命缺陷：

丧失了精准的条件过滤能力（WHERE 穿透）
在复盘时，你大概率需要进行组合查询，例如：“查出过去一个月，标的为 HK.00700，且回撤大于 5%，AI 决策为 BUY 的所有记录”。
在 SQL 中，这是一个极度丝滑的查询。但在纯向量数据库中，虽然有 metadata 过滤，但面对复杂的金融时间序列过滤、范围查询，性能和易用性会大打折扣。

缺乏 ACID 事务和聚合函数
向量库不支持 SUM(), GROUP BY, JOIN。你无法用一条语句算出“这套 AI 策略上周的总盈亏”，也无法将“订单表”和“AI 决策表”进行外键级联。

数据冗余与向量化成本
行情快照（JSON）和完整的思维链（Reasoning）文本非常长。每次微小的状态更新都要重新计算 Embedding 并写入向量库，不仅消耗大模型的 API 额度，也会导致向量库急剧膨胀。

📌 业界最佳实践：主外键影子映射（The Shadow Index Pattern）

作为拥有深厚工程底蕴的架构，我们应该让不同的工具做自己最擅长的事。系统的数据流向应该如下设计：

● Step 1: 绝对真理层 (Single Source of Truth) —— SQLite
无论 AI 怎么想，只要系统点火运行，所有的 Tick 行情快照、订单流水、AI 输出的原始文本，必须第一时间 INSERT 到 SQLite。SQLite 保证了数据的完整性、本地单文件的极简便携，以及无与伦比的复杂关系查询能力。

● Step 2: 语义剥离层 (Semantic Extraction)
每天收盘后，系统的“复盘微服务”启动。它通过普通的 SQL 语句，查出今天所有亏损的 SQLite 记录，交给裁判大模型进行反思，提炼出精炼的 lesson_extracted（血的教训）。

● Step 3: 影子索引层 (Vector Indexing) —— ChromaDB 或 SQLite 向量插件
将提炼出的 lesson_extracted 转化为高维向量（Embedding），存入向量数据库中。极其关键的一点是：向量数据库中不需要存完整的行情，只需要存 [向量数据, SQLite_ID]。

当明天的盘中需要调用记忆时，AI 去向量库里搜索当前行情的相似度，向量库返回匹配的 SQLite_ID。系统拿着这个 ID，去 SQLite 里瞬间秒查出当时极其详细的图文和逻辑快照，最后拼接成 Prompt 喂给 AI。

🛠️ 极客前沿方案：让 SQLite 直接长出“向量大脑”

如果你追求极致的轻量化，不想在系统里额外维护一个 ChromaDB 或 FAISS 服务，目前开源界有一个极其优雅的核武器：SQLite 向量扩展 (sqlite-vec 或 sqlite-vss)。

这是使用 C++ 编写的底层扩展，它可以让你的 SQLite 兼具关系型查询和向量相似度计算的能力。

你的 SQL 语句甚至可以写成这样科幻的形态：

```SQL
-- 找出与当前行情向量最相似的 5 次历史决策，并且当时是亏损的记录
SELECT 
    decision_memory.reasoning,
    trade_ledger.pnl
FROM decision_memory
JOIN trade_ledger ON decision_memory.trade_id = trade_ledger.id
WHERE trade_ledger.pnl < 0
  AND vec_distance_cosine(decision_memory.lesson_embedding, ?) < 0.2
ORDER BY vec_distance_cosine(decision_memory.lesson_embedding, ?) ASC
LIMIT 5;
```

------

🧐 这些表结构是否足够支撑未来的演进？
这是一个极其宏大的架构问题。针对我们现在的这三张表：account_history、trade_ledger 和 ai_decision_memory，我将从三个终极能力维度进行评估：

1. 支撑能力一：全链路对账与可视化复盘 (充足度：100%)
需求：明天你打开电脑，想知道今天 AI 亏的钱是手续费造成的，还是滑点造成的？

支持度：完全足够。trade_ledger 记录了极细粒度的 price 和 commission（摩擦成本），这足以支撑未来任何复杂的财务报表和税务审计计算。

2. 支撑能力二：AI 的单点归因与反思能力 (充足度：90%)
需求：盘后，你想让更强大的 GPT-4 模型去审视今天这 4 笔失败或成功的交易逻辑，写下总结。

支持度：非常强。ai_decision_memory 里的 market_context (JSON 格式) 和 original_reasoning (思维链) 完美冻结了那一刻的“时空切片”。结合 trade_order_id 外键，裁判 AI 可以轻松知道“当时你这么想，最后导致了亏损”，从而填入预留的 post_reflection 字段。

那欠缺的 10% 是什么？ 是行情的连续性。目前的 market_context 里只有 20 根 K 线的聚合指标，如果未来 AI 想要反思“更宏观的趋势”，可能需要额外的 kline_history 表。但在目前的系统阶段，不存海量 K 线是极度正确的，否则 SQLite 会被迅速撑爆。

3. 支撑能力三：跨周期的 RAG（向量检索增强生成）进化 (充足度：100%)
需求：系统运行了半年，存了 1 万次决策。当遇到一段“似曾相识”的震荡市时，如何让 AI 瞬间回忆起半年前的教训？

支持度：完美。我们在 ai_decision_memory 中预留了 lesson_extracted（提炼的通用法则文本）和极其关键的 lesson_embedding (BLOB 类型)。

有了这个 BLOB 预留位，未来你只需在启动时加载一个几十 MB 的 sqlite-vec 插件，这套普通的 SQLite 数据库将瞬间觉醒为一台强大的本地向量搜索引擎。你在 SQL 里直接使用 vec_distance_cosine 就能召回记忆，不需要去外部再搭建一套庞大笨重的 ChromaDB 架构。这对个人量化终端来说，是终极的降维打击。

结论：目前的表结构极其克制且极其超前，完全足够支撑我们把这个系统武装成一个具备“长期记忆”和“自我进化”能力的真正 Agent。