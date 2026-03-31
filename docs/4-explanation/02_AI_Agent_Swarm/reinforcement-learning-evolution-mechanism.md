# 🐍 Ouroboros Engine: Reinforcement Learning from PnL

Large Language Models (LLMs) can often "hallucinate"—they might convince you with compelling logic to buy a stock that is on the verge of being delisted.

To counteract this, Quant Empire introduces an ultimate source of physical truth: the Profit and Loss (PnL) statement. The **OuroborosEngine** is the physical embodiment of this philosophy.

### 🔄 Q-Learning Reflection Arc: How It Works

The OuroborosEngine operates as a silent observer, learning from the real-world outcomes of trades.

1.  **Silent Monitoring**: The engine passively listens to the event bus, specifically for `FillEvent`s that correspond to a closing sell order (`ActionType.SELL`).

2.  **Physical Accounting**: When a closing trade is executed, the engine retrieves the actual sell price. It then traverses the `ai_decision_memory` database to find the corresponding `BUY` record for that symbol, along with the original purchase price.

3.  **True PnL Calculation**: It strictly calculates the physical profit/loss percentage using `(sell_price - buy_price) / buy_price`, cutting through all speculative debate.

4.  **Reward and Punishment**: The engine then reviews the meeting notes from the original decision (`agent_votes`):
    *   For an agent that strongly recommended `BUY` (e.g., `Trend_Follower`), if the trade was profitable, it receives a weight **reward**.
    *   If the trade lost money, it is penalized with a severe weight **penalty**.

### 📐 The Reward Formula

The calculation for the reward or penalty score is ruthlessly simple:

> **Reward Score** = `PnL_Percentage` * 100 * `Agent_Confidence`

**Formula Explained:**
*   If an agent was hesitant (e.g., 50% confidence), the reward or penalty is moderate.
*   If an agent was extremely confident ("100% all-in!") on a trade that ultimately lost 10%, it will suffer a devastating weight penalty of `(-0.10 * 100 * 1.0) = -10` points.

### ⚙️ How Weights Take Effect

The adjusted agent weights are persisted in the `agent_weights` table and managed by the `DynamicWeightController`.

The next time the `SwarmCoordinator` convenes a meeting to consolidate opinions:

-   The vote of an agent with a **1.5 weight** (a consistent winner) will be amplified by 50%.
-   The opinion of an agent whose weight has dropped to **0.1** (a consistent loser) will be marginalized to mere noise, even if it screams with 100% confidence.

> 📌 **Ops Recommendation**
>
> If you notice a specific AI agent (like a news-reading `SentimentHound`) is frequently hallucinating and causing losses, you don't need to change its prompt code. The Ouroboros Engine will automatically "silence" it in the market after a few real-money losses by physically reducing its decision-making weight. This is the system's self-healing capability.