# 🧊 Smart Order Execution: TWAP & Iceberg Algorithms

In illiquid markets or during large-volume trades, sending a single large market order can make you a target for high-frequency trading (HFT) bots, leading to significant price **slippage**.

The `AlgoExecutionEngine` in Quant Empire is the stealth armor designed specifically to hide the system's footprint and reduce transaction friction.

---

## 🌊 TWAP: The Time-Weighted Iceberg

When the central AI brain issues a trade signal and specifies `TWAP` (Time-Weighted Average Price) in the `algo_name` parameter, the `AlgoExecutionEngine` takes control of the order.

### Execution Pipeline Explained

1.  **Intercept Parent Order**: The engine intercepts a parent order marked as `TWAP`, for instance, to buy 5,000 shares over a total duration of 1800 seconds (30 minutes).

2.  **Align to Lot Size**: The engine checks the dictionary for the instrument's lot size (e.g., 100 shares for Tencent on the Hong Kong Stock Exchange).

3.  **Calculate Density**: Based on its configuration, the system decides to split the 5,000 shares into 10 child orders, averaging one 500-share order every 180 seconds.

4.  **Apply Anti-Detection Jitter**: If orders are sent at a strict 180-second interval, they can be easily detected by HFT bots. To prevent this, the system multiplies the interval by a random float between 0.8 and 1.2. The next order might be sent after 144 seconds or 216 seconds, making the pattern unpredictable.

5.  **Dispatch Child Orders**: The engine forges a clean `OrderRequestEvent`, erases the `algo_name` to appear as a standard order, and sends the smaller, "clean" child order to the exchange.

---

### 🛠️ How to Invoke the Algorithm from a Strategy

The AI brain's `CIOJudgeEngine` is guided by a prompt that allows it to generate a structured request like the following:

```json
{
  "action": "BUY",
  "reason": "Optimistic on long-term trend, but using an iceberg order to accumulate shares slowly due to slippage concerns.",
  "confidence": 90,
  "order_type": "MARKET",
  "limit_price": 0,
  "algo_name": "TWAP",
  "algo_duration": 1800
}
```

---

### 💡 Safety and Graceful Degradation

The `AlgoExecutionEngine` is intelligent. If it detects that the number of shares to be purchased is very small (e.g., less than 3 lots), it will log a `[TWAP Degraded]` warning, determining that splitting the order is pointless and wastes API quota. It will then degrade the execution to a single, full-quantity order.

> #### 🚨 Async Cancellation and Safe Shutdown
>
> All `TWAP` tasks are managed in an `asyncio.Task` dictionary. If the system undergoes a forced shutdown, the engine iterates through all active slicing tasks and calls `.cancel()` on them. This ensures no runaway "ghost orders" are left pending in the system.