# 🛡️ How to Configure the Industrial-Grade Risk Engine

In Quant Empire, "how not to lose money" has a higher system-level priority than "how to make money." This guide will help you understand and configure the compliance and risk management network, also known as the "three-dimensional anti-sawtooth armor."

## ⚖️ Pre-Trade Compliance Engine (`ComplianceRuleEngine`)

This is the physical customs checkpoint deployed before the AI brain. It uses a fail-fast mechanism; if any single rule fails, all subsequent validations are canceled to prevent wasting resources.

### Core Rule Library (`rules.py`)

- **`MacroRegimeRule`**: Suppresses trades based on the market regime. When the market is in a `BEAR_CRASH`, it forcibly prohibits buying from a zero position to prevent the model from "catching a falling knife."
- **`VolatilityWakeupRule`**: Prevents trading in stagnant markets. If the current price has moved less than a configurable threshold (e.g., 0.3%) since the last evaluation, it refuses to wake up the AI.
- **`TrendFilterRule`**: Acts as a right-side confirmation. In a one-sided downtrend, it physically rejects all buy intentions where the current price is below the EMA20 mid-term moving average.
- **`GlobalCircuitBreakerRule`**: The global kill switch. It monitors the high-water mark of total assets and forces a 24-hour system-wide hibernation if the single-day drawdown exceeds a threshold like 8%.

### 💡 Development Guide: How to Write a Custom Rule

If you want to add a rule like "no new long positions on Friday afternoons":

1.  **Inherit from `BaseRule` in `rules.py`:**

    ```python
    from quant_system.core.ports import BaseRule, PreFlightContext
    import datetime

    class FridayNoTradeRule(BaseRule):
        def evaluate(self, ctx: PreFlightContext) -> None:
            if ctx.is_rejected or ctx.action != "BUY":
                return

            # Assuming current_time is a Unix timestamp
            dt = datetime.datetime.fromtimestamp(ctx.current_time)
            if dt.weekday() == 4 and dt.hour >= 14:
                ctx.reject(
                    "New long positions are forbidden after 14:00 on Fridays "
                    "to avoid weekend black swan events."
                )
    ```

2.  **Mount your new rule in the pipeline (e.g., in `compliance_engine.py`):**

    ```python
    self.post_decision_pipeline: List[Any] = [
        GlobalCircuitBreakerRule(self),
        FridayNoTradeRule(), # Mount your new rule
        # ... other rules
    ]
    ```

## ⚔️ Post-Trade Dynamic Risk Manager (`DynamicRiskManager`)

This is the "personal bodyguard" that activates after an order is filled. It runs in an independent component and listens for `TickEvent`s to manage open positions.

### Five Real-Time Defense Mechanisms

- **ATR Trailing Stop Loss**: After a position is opened, the initial stop-loss is set at `current_price - 2*ATR`. As the price hits new highs, the stop-loss level moves up automatically. It only moves up, never down.
- **Break-Even Trigger**: When unrealized profit reaches 1x the risk exposure, the stop-loss is forcibly moved to your entry price, ensuring the trade cannot become a loss.
- **Profit Scaling-Out**: When unrealized profit reaches 2x or 3x the risk exposure, a partial close order is automatically triggered to lock in profits on a portion (e.g., 50%) of the position.
- **Time-Decay Exit**: If a position has been open for longer than a preset number of bars (e.g., 24 five-minute bars) and is still at a loss or stagnant, it is considered a failed trade and is forcibly liquidated at the market price.
- **Penalty Box**: If a symbol is stopped out by risk management once, it's banned from trading for 4 hours. If it happens twice in 24 hours, the ban is extended to 24 hours. Three times, and it's banned until the following week.

> 🚨 **Ops Warning**
>
> All state for the risk engine (like loss streaks, current trailing stop levels) is asynchronously persisted to the database via `aiosqlite`. Do not arbitrarily delete `data/quant_system.db`, as this will cause the system to lose its memory of stop-loss levels for current positions, leaving your capital exposed.