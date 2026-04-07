# 📊 How to Use the Dashboard for Performance Tracking

The system includes a built-in web dashboard for monitoring live trading telemetry and backtest results.

## 1. Starting the Dashboard

The dashboard is built with frameworks like Streamlit, Dash, or FastAPI + front-end. Run the app from the root directory:

```bash
cd dashboard
python app.py
```
*(Or use the specific command defined in your `deploy.sh` or documentation).*

## 2. Key Metrics Tracked

The `PerformanceTracker` (`src/plugins/analytics/performance_tracker.py`) calculates and stores metrics in the database. The dashboard visualizes:

- **Equity Curve:** The absolute growth of the portfolio over time.
- **Max Drawdown (MDD):** The largest peak-to-trough drop in account value.
- **Win Rate:** Percentage of profitable trades vs. losing trades.
- **Profit Factor:** Gross Profit divided by Gross Loss.
- **Sharpe Ratio:** Risk-adjusted return metric.

## 3. Reviewing AI Audits

The dashboard also integrates with the `AIAuditor` (`src/plugins/analytics/ai_auditor.py`), allowing you to click on specific trades and read the AI's internal reasoning, features at the time of trade, and post-trade reflections.

## 4. Exporting Data

You can export the raw trade ledger and performance metrics to CSV via the dashboard UI or by querying the `quant_system.db` database directly.
