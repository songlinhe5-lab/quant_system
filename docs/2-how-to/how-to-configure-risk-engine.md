# 🛡️ How to Configure the Industrial-Grade Risk Engine

In Quant Empire, "how not to lose money" has a higher system-level priority than "how to make money." This guide will help you understand and configure the compliance and risk management network, also known as the "three-dimensional anti-sawtooth armor."

This armor operates across three distinct phases of the trading lifecycle: **Pre-Trade (Strategy Layer)**, **At-Trade (Execution Layer)**, and **Post-Trade (Position Layer)**.

## ⚖️ Phase 1: Pre-Trade Compliance Engine (`ComplianceRuleEngine`)

This is the physical customs checkpoint deployed *before* the AI brain is even awakened. It uses a fail-fast mechanism (DAG concurrency); if any single rule fails, all subsequent validations are canceled to prevent wasting expensive LLM Token resources.

### Core Rule Library (`rules.py` -> `PreFlightContext`)

*   **`MarketTimeRule`**: Strictly blocks operations outside regular trading hours (e.g., US market weekends or pre-market/after-hours). It directly sleeps the LLM to save costs.
*   **`VolatilityWakeupRule`**: Prevents trading in stagnant markets. If the current price has moved less than a configurable threshold (e.g., 0.3%) since the last evaluation, and there is no news catalyst, it refuses to wake up the AI.
*   **`MeetingCooldownRule` & `SignalCooldownRule`**: Prevents the AI from repeatedly analyzing the same symbol within a short period, acting as a token-burn prevention mechanism.
*   **`LogicPositionRule`**: Validates basic intentions against current positions (e.g., blocking a `SELL` order if the physical position is 0, or blocking a `BUY` if the maximum position limit is already reached).
*   **`MacroRegimeRule`**: Suppresses trades based on the market regime. When the market is in a `BEAR_CRASH`, it forcibly prohibits waking up the AI to buy from a zero position, preventing the model from "catching a falling knife."
*   **`TrendFilterRule`**: Acts as a right-side confirmation. In a one-sided downtrend, it physically rejects all buy intentions where the current price is below the EMA20 mid-term moving average.
*   **`GlobalCircuitBreakerRule`**: The global kill switch. It monitors the high-water mark of total assets and forces a 24-hour system-wide hibernation if the single-day drawdown exceeds a threshold like 8%.

### 💡 Development Guide: How to Write a Custom Pre-Flight Rule

If you want to add a rule like "no new long positions on Friday afternoons":

1.  **Inherit from `BaseRule` in `rules.py`:**

    ```python
    from src.plugins.risk.rules import BaseRule, PreFlightContext
    from datetime import datetime
    import pytz

    class FridayNoTradeRule(BaseRule):
        def evaluate(self, ctx: PreFlightContext) -> None:
            if ctx.is_rejected or ctx.action != "BUY":
                return

            # Convert to US Eastern Time
            ny_tz = pytz.timezone('America/New_York')
            now_ny = datetime.fromtimestamp(ctx.current_time, ny_tz)
            
            if now_ny.weekday() == 4 and now_ny.hour >= 14:
                ctx.reject(
                    "New long positions are forbidden after 14:00 (EST) on Fridays "
                    "to avoid weekend black swan events."
                )
    ```

2.  **Mount your new rule in the pipeline (`compliance_engine.py`):**

    ```python
    self.post_decision_pipeline: List[Any] = [
        GlobalCircuitBreakerRule(self),
        FridayNoTradeRule(), # Mount your new custom rule
        PenaltyBoxRule(self.signal_cooldown, self.last_signal_time),
        # ... other rules
    ]
    ```

---

## 🛑 Phase 2: At-Trade Execution Risk Pipeline (`RiskPipeline`)

This is the ultimate physical barrier just milliseconds before an order is sent to the broker. It operates statelessly, reading the live portfolio memory book to validate limits and block high-concurrency illusions.

### Extreme Execution Defenses (`OrderContext`)

*   **Whipsaw VETO (Anti-Wash Trading)**: Remembers the last filled direction for a symbol. If a reverse order arrives within a specific cooldown (e.g., 1 hour), it violently rejects the order to prevent being chopped up in a volatile sideways market.
*   **Pre-Authorization Lock (Buying Power Illusion)**: To prevent concurrent buy orders from exceeding actual cash, it instantly locks the required funds (`frozen_amount`) in memory upon order approval. If an order fails or times out after 30 seconds, the funds are released.
*   **Portfolio Kill-Switch (50% Exposure Limit)**: Tracks the daily cumulative buy intent. If a new buy order would push the daily deployed capital beyond 50% of the *total portfolio value*, the system physically trips the breaker, preventing concentrated blowups on black swan days.
*   **`SystemHealthRule` (OOM & Lag Kill Switch)**: Monitors system telemetry. If RAM usage exceeds 90% or API latency exceeds 2.0 seconds, it forcibly rejects all new *BUY* orders (allowing emergency liquidation but preventing new entries at heavily slipped prices).
*   **`VaRBasedRiskRule`**: Evaluates the real-time Value at Risk (VaR). If the estimated VaR ratio exceeds a predefined limit (e.g., 8%), it blocks further risk accumulation.
*   **`SymbolConcentrationRule`**: Ensures no single symbol's weight exceeds a massive threshold (e.g., 25% of the total portfolio).
*   **`CapitalSizingRule`**: Ensures the order quantity aligns with broker Lot Sizes (e.g., preventing fractional share orders where unsupported) and that sufficient cash exists (including a 2% slippage buffer for market orders).
*   **`NakedShortRule`**: A final physical check against the live broker position to strictly forbid naked shorting.

---

## ⚔️ Phase 3: Post-Trade Dynamic Risk Manager (`DynamicRiskManager`)

This is the "personal bodyguard" that activates *after* an order is filled. It runs in an independent component, listens for `TickEvent`s to manage open positions, and ensures the system doesn't lose memory if restarted.

### Five Real-Time Defense Mechanisms

*   **ATR Trailing Stop Loss**: After a position is opened, the initial stop-loss is set at `current_price - 2*ATR`. As the price hits new highs, the stop-loss level moves up automatically (ratchet mechanism). It only moves up, never down.
*   **Break-Even Trigger (1R)**: When unrealized profit reaches 1x the initial risk exposure (1R), the stop-loss is forcibly moved slightly above the entry price (to cover fees), ensuring the trade cannot become a loss.
*   **Scale-Out Profit Taking (2R/3R)**: When unrealized profit reaches 2x or 3x the risk exposure, a partial close order is automatically triggered to lock in profits on a portion (e.g., 50%) of the position, leaving the rest as a runner.
*   **Time-Decay Exit**: If a position has been open for longer than a preset number of bars (e.g., 24 K-line bars) and is still at a loss or stagnant near the entry point, it is considered a failed trade and is forcibly liquidated at the market price to free up capital.
*   **Exponential Penalty Box (Small Dark Room)**: If a symbol is stopped out or liquidated by risk management, it triggers an exponential backoff penalty (emitting a `PenaltyBoxEvent`):
    *   *First Loss*: Banned for a 4-hour cooldown.
    *   *Second Loss (within 24h)*: Sealed away for a 24-hour cooldown.
    *   *Third Loss (within 24h)*: Categorized as extremely toxic and banned for 7 days (168 hours).

> 🚨 **Disaster Recovery Warning (SQLite WAL)**
>
> To survive power outages or crashes, all critical state for both the `ComplianceRuleEngine` (cooldowns, penalty boxes, high-water marks) and the `DynamicRiskManager` (trailing stop levels, loss streaks) is asynchronously persisted to a central database (`data/quant_system.db`) using `aiosqlite`.
> 
> **Do not arbitrarily delete `data/quant_system.db`**, as this will cause the system to lose its memory of stop-loss levels for active positions and penalty box sentences, leaving your capital exposed!