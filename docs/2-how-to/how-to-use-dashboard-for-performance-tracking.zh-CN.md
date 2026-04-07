# 📊 如何使用 Dashboard 监控绩效

系统包含一个内置的 Web 仪表盘 (Dashboard)，用于监控实盘交易遥测数据和回测结果。

## 1. 启动 Dashboard

Dashboard 是使用 Streamlit、Dash 或 FastAPI + 前端等框架构建的。从根目录运行应用程序：

```bash
cd dashboard
python app.py
```
*(或者使用 `deploy.sh` 或文档中定义的特定命令)。*

## 2. 追踪的关键指标

绩效追踪器 (`PerformanceTracker`, `src/plugins/analytics/performance_tracker.py`) 计算指标并将其存储在数据库中。Dashboard 可视化以下内容：

- **净值曲线 (Equity Curve):** 投资组合随时间的绝对增长。
- **最大回撤 (Max Drawdown, MDD):** 账户价值最大的从峰值到谷底的跌幅。
- **胜率 (Win Rate):** 盈利交易占总交易的百分比。
- **盈亏比 (Profit Factor):** 总盈利除以总亏损。
- **夏普比率 (Sharpe Ratio):** 经风险调整后的收益指标。

## 3. 回顾 AI 审计记录

Dashboard 还与 AI 审计员 (`AIAuditor`, `src/plugins/analytics/ai_auditor.py`) 集成，允许你点击特定交易并读取 AI 的内部推理、交易时的特征数据以及交易后的反思。

## 4. 导出数据

你可以通过 Dashboard 的 UI 或直接查询 `quant_system.db` 数据库，将原始交易记录和绩效指标导出为 CSV 文件。