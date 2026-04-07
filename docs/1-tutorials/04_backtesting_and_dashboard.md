# ⏪ 时光倒流：运行历史回测与查看仪表盘

在将任何 AI 策略投入实盘之前，我们必须进行严格的历史回测。Quant Empire 的架构之美在于：**回测和实盘使用的是同一套业务代码**。

我们只需将底层的时间齿轮从“现实世界”拨到“历史时光机”。

## 1. 切换为回测时钟 (BacktestClock)

打开你的 `config.yaml`。找到 `system.clock` 配置项。

```yaml
system:
  # 将 RealtimeClock 替换为 BacktestClock
  clock: "BacktestClock"
  
  # 配置时光机的时间范围 (Unix 时间戳或 ISO 字符串，具体看实现)
  backtest_start: "2023-01-01 09:30:00"
  backtest_end: "2023-12-31 16:00:00"
```

## 2. 切换行情提供商与券商

在回测模式下，我们不能去监听实时的 WebSocket，而是要加载历史数据（如 CSV 或数据库）。

同时，确保你的执行通道是 `MockBroker`（模拟券商），否则时光机产生的假订单会发往真实的华尔街！

```yaml
plugins:
  providers:
    # 启用历史 CSV 数据回放引擎
    - class: src.plugins.providers.csv_playback_provider.CsvPlaybackProvider
      file_path: "data/history/AAPL_2023.csv"
      
  brokers:
    # 绝对确保这里是 MockBroker！
    - class: src.plugins.brokers.mock_broker.MockBroker
```

## 3. 运行时光机

运行 `python main.py`。

你将发现日志刷新的速度极快！这是因为系统不再受限于现实时间的流逝。`BacktestClock` 会以 CPU 能达到的最快速度（Event Loop Tick）驱动时间前进。原本需要一年的交易，可能在几秒钟内就跑完了。

## 4. 启动 Dashboard 分析战报

当回测完成后，所有的交易记录、资金变动（Equity Curve）和 AI 决策的逻辑依据（Rationale）都已被史官（`DataRecorder` 插件）保存在了 `data/quant_system.db` 数据库中。

此时，打开一个新的终端窗口，启动我们的战术指挥中心：

```bash
# 确保在激活的虚拟环境中
streamlit run dashboard/app.py
```

在浏览器中打开 Dashboard 地址（通常是 `http://localhost:8501`）。

你可以直观地看到：
*   **资金曲线 (Equity Curve)**：你的策略赚了还是亏了？最大回撤 (Max Drawdown) 是多少？
*   **交易日志 (Trade Ledger)**：每一笔买卖的精确入场和出场点位。
*   **AI 审计记录 (AI Auditor)**：点击任意一笔交易，你可以看到当时系统的宏观状态、因子数值，以及 AI 大脑在那个瞬间是如何思考的！