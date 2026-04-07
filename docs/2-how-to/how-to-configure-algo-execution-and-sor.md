# ⚡ How to Configure Algo Execution and Smart Order Routing (SOR)

For large institutional orders, sending a single massive market order will cause severe slippage. This guide explains how to configure the Algo Execution Engine to slice orders.

## 1. The Algo Execution Engine

The `AlgoExecutionEngine` (`src/plugins/execution/algo_execution_engine.py`) intercepts large `OrderRequestEvent`s and breaks them down into smaller child orders.

## 2. Supported Algorithms

- **TWAP (Time-Weighted Average Price):** Slices the order evenly over a specified time window.
- **Iceberg:** Submits small visible chunks of the order while keeping the rest hidden from the public order book.

## 3. Configuration

Update your execution settings to define the thresholds for algorithmic trading.

```yaml
execution:
  algo_engine:
    enabled: true
    twap_threshold_shares: 5000     # Use TWAP if order > 5000 shares
    iceberg_threshold_usd: 100000   # Use Iceberg if order value > $100,000
    default_slice_duration: 300     # 5 minutes for TWAP slices
```

## 4. Smart Order Routing (SOR)

The SOR (`src/plugins/execution/smart_order_router.py`) decides *where* to send the child orders if multiple broker connections are available, optimizing for the lowest fees or best execution price.
