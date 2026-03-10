# 🌌 Quant Empire - 全息指挥室 (Dashboard) 设计与数据规则文档

## 1. 架构定位
Dashboard (v0.5) 是 Quant Empire 的“上帝视角”观测塔。它秉持 **“读写分离”** 原则，不直接干预交易引擎的运行，而是通过 `SQLite` 数据库作为总线，实时映射 `main.py` (实盘/模拟盘引擎) 和 `daily_auditor.py` (复盘脚本) 产生的时序数据。

## 2. 数据源映射 (Data Lineage)

| 前端模块 | 数据源表 (SQLite) | 对应底层架构组件 | 更新频率 |
| :--- | :--- | :--- | :--- |
| **资产指标卡 (HUD)** | `account_history` | `MemoryPortfolio` / `DataRecorder` | 每 60 秒 (或 Tick) |
| **资金净值轨迹图** | `account_history` | `MemoryPortfolio` | 实时拉取最新 500+ 条 |
| **右侧最新指令流** | `ai_decision_memory` | `AIAgentStrategy` | 仅捕获 BUY / SELL |
| **底部 AI 思维矩阵** | `ai_decision_memory` | `AIAgentStrategy` & `AIAuditor` (Gemini) | 实时心跳 (包含 HOLD) |

## 3. 核心指标计算规则

### 3.1 资产指标卡 (Top Metrics)
* **帝国总资产 (Total Equity)**：直接读取 `account_history` 表最新一条的 `total_assets`。对于港股市场，单位锁定为 `HK$`。
* **日内盈亏 (Daily PnL)**：`当前总资产 - 本日第一笔快照总资产`。用于快速评估当日策略表现。
* **重火力现金 (Free Cash)**：账户中尚未被冻结、可用于买入的可用现金。
* **仓位暴露度 (Exposure)**：`持仓市值 (positions_value) / 总资产 (total_assets) * 100%`。反映当前市场的风险敞口。
* **系统最大回撤 (Max DD)**：全局时间序列内的峰值回落百分比。计算公式：`min((当前资产 - 历史最高资产) / 历史最高资产) * 100%`。

### 3.2 高精度资金轨迹图 (Equity Curve)
* **Y轴缩放规则 (极微距模式)**：Y 轴起点**不固定为 0**，而是动态锁定为 `[当前周期最低资产 * 0.999, 最高资产 * 1.001]`。这样可以清晰呈现哪怕 0.1% 的资金异动。
* **信号叠加 (Signal Markers)**：通过 Pandas 的 `merge_asof` 函数，将 AI 的 `BUY/SELL` 时间戳进行“向后最近邻对齐”，从而将红绿三角精准锚定在资金曲线上。

### 3.3 潜意识矩阵 (Decision Matrix)
* **置信度条 (Confidence Bar)**：提取 DeepSeek 结构化输出中的 `Confidence` 字段，以进度条形式展现。
* **思维链 (Chain of Thought)**：完整暴露 AI 做出决策前分析 MA、MACD、量价关系的原生英文逻辑。
* **反思池 (Lesson Extracted)**：展示隔夜 Gemini 盘后总结的错题本数据，如果为 `None`，代表该笔交易尚在持仓中或未触及反思阈值。

## 4. UI 视觉规范
* **背景色调**：深空黑 (`#1A1B26`)
* **买入 / 做多 / 安全**：极客绿 (`#00FF7F` / `#00FF00`)
* **卖出 / 做空 / 警告**：警报红 (`#F7768E` / `#FF0000`)