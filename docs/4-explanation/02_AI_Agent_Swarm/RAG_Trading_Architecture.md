# Quant Empire - 异构双脑 RAG 交易架构白皮书

## 1. 核心理念：双脑协作网络 (The Dual-Brain Architecture)

在传统量化系统中，策略是死板的代码；而在基于单一大模型的系统中，AI 往往因为上下文遗忘而变成“金鱼记忆”。
Quant Empire 独创了**“异构双脑协作”**架构，将系统分为两个独立的 AI 角色，完美发挥不同模型的专长：

* **🧠 左脑：执行官 (The Trader) - DeepSeek**
    * **特质**：极速、低成本、逻辑推理能力极强。
    * **职责**：在盘中高频运行，每隔几分钟处理一次 K 线切片，做出 `BUY/SELL/HOLD` 决策。
    * **限制**：它只看当下，没有长期记忆。
* **🧘‍♂️ 右脑：审计官 (The Auditor) - Gemini 2.5 Flash & Embedding**
    * **特质**：大上下文窗口、反思归纳能力绝佳、具备原生高维向量转化能力。
    * **职责**：每天盘后离线运行，审视 DeepSeek 白天做的决策和盈亏，提取“血泪教训”，并将其转化为 3072 维的数学向量存入数据库。

---

## 2. 跨物种交流：Gemini 的经验如何喂给 DeepSeek？

这是一个典型的 **RAG (Retrieval-Augmented Generation，检索增强生成)** 过程。
系统并不是把看不懂的 3072 维浮点数（向量）直接塞给 DeepSeek，而是**把向量当作“钥匙”，去开锁提取“文字教训”**。



### 完整的生命周期 (The Lifecycle of a Lesson)

#### 阶段一：结绳记事（盘后 Gemini 提炼经验）
1. DeepSeek 白天亏了钱（比如：MACD 死叉时逆势抄底被套）。
2. 盘后，**Gemini** 看了交易记录，生成一句英文教训：*"Never buy against a strong downward MACD momentum without structural support."* (文本)。
3. **Gemini Embedding** 将这句话和当时的行情上下文，转化为 `[0.012, -0.045, ...]` 共 3072 维的**高维向量**，存入 SQLite。

#### 阶段二：似曾相识（盘中向量检索）
1. 第二天盘中，市场再次出现“MACD 死叉暴跌”的形态。
2. 系统在让 DeepSeek 决策前，先截取当前行情，调用 **Gemini Embedding** 把它变成一个 3072 维的**查询向量**。
3. 系统在 SQLite 中用 Numpy 计算**余弦相似度 (Cosine Similarity)**，发现当前向量与昨天亏钱的那条记忆向量，相似度高达 92%！
4. 系统顺藤摸瓜，提取出昨天对应的那句英文教训。

#### 阶段三：记忆注入（DeepSeek 觉醒）
系统在发给 DeepSeek 的 Prompt 中，强行插入一段 `[SYSTEM MEMORY ALERT]`，最终 DeepSeek 看到的完整 Prompt 是这样的：

> **System Prompt 给 DeepSeek:**
> 你是一个顶级的量化交易 AI。
> 当前行情：MACD 快速向下，价格跌破均线...
> 
> **[SYSTEM MEMORY ALERT] (这是 Gemini 传授的经验)**
> 警告！你曾在极其类似的市场环境下进行过交易，结果是 亏损 (-2.5%)。
> 当时你总结的教训是："Never buy against a strong downward MACD momentum without structural support."
> 
> 请结合上述血泪教训，严格给出你现在的决策！

#### 阶段四：知行合一
DeepSeek 读懂了这段英文，它的逻辑引擎立刻触发警报：“既然上次在这种情况买入亏了，这次我绝对不买！”
最终输出：`{"action": "HOLD", "reason": "System memory indicates high risk in buying against this MACD momentum..."}`。

---

## 3. 架构优势 (Why it's brilliant?)

1. **绝对的降本增效**：盘中高频（一天可能几百次调用）使用超高性价比的 DeepSeek；盘后低频（一天十几次）使用功能全面的 Gemini。用最少的 Token 费用实现了最顶级的 AI 表现。
2. **打破信息茧房**：Gemini 属于 Google 系，DeepSeek 属于国内顶尖模型。两者的训练语料和思维盲区不同。Gemini 的“旁观者清”能有效纠正 DeepSeek 的“当局者迷”，实现多模型优势互补。
3. **系统具备了“成长性”**：传统的量化策略写死后，胜率是固定的。而这套系统运行的时间越长，数据库里的 `lesson_embedding` 就越丰富。它会自己踩坑、自己总结、自己避坑，随着时间推移，胜率会逐渐收敛到一个极高的数据。这就是 AI 交易的终极形态。