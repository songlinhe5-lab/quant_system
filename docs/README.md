# 🤖 AI Quant System - 文档索引导读

这份文档体系系统化地拆解了量化交易系统的设计理念、架构蓝图与核心组件。请按照以下分类逐步进行整体 Review：

## 1. 核心架构体系 (Core Architecture)
奠定整个量化交易系统的理论基础与宏观系统架构设计。

* 📄 [架构白皮书 (ARCHITECTURE_WHITE_PAPER.md)](./Core_Architecture/ARCHITECTURE_WHITE_PAPER.md)
* 📄 [系统总架构图 (ARCHITECTURE.md)](./Core_Architecture/ARCHITECTURE.md)
* 📄 [实盘/回测双轨架构 (DUAL_TRACK_ARCHITECTURE.md)](./Core_Architecture/DUAL_TRACK_ARCHITECTURE.md)

## 2. 数据源与网关集群 (Data & Gateway)
阐述外部行情接入、内部数据分发路由与各类数据源对接的标准化方案。

* 📄 [市场数据接入策略 (MARKET_DATA_STRATEGY.md)](./Data_And_Gateway/MARKET_DATA_STRATEGY.md)
* 📄 [极速数据流架构 (MARKET_DATA_STREAMING_ARCH.md)](./Data_And_Gateway/MARKET_DATA_STREAMING_ARCH.md)
* 📄 [SOP：数据路由标准作业程序 (SOP_DATA_ROUTING.md)](./Data_And_Gateway/SOP_DATA_ROUTING.md)
* 📄 [美股独立网关架构 (US_MARKET_GATEWAY_ARCH.md)](./Data_And_Gateway/US_MARKET_GATEWAY_ARCH.md)
* 📄 [统一数据网关抽象 (ARCHITECTURE_DATA_GATEWAY.md)](./Data_And_Gateway/ARCHITECTURE_DATA_GATEWAY.md)

## 3. 核心业务引擎 (Core Engines)
支撑系统运转的五脏六腑，从数据预处理、风控防火墙到底层状态持久化。

* 📄 [高阶特征加工引擎 (ARCHITECTURE_FEATURE_ENGINE.md)](./Core_Engines/ARCHITECTURE_FEATURE_ENGINE.md)
* 📄 [系统风控引擎 (ARCHITECTURE_ADVANCED_RISK_ENGINE.md)](./Core_Engines/ARCHITECTURE_ADVANCED_RISK_ENGINE.md)
* 📄 [AI 原生状态与记忆数据库 (AI_NATIVE_DB_ARCH.md)](./Core_Engines/AI_NATIVE_DB_ARCH.md)
* 📄 [时间沙漏：回测时钟引擎 (ARCHITECTURE_BACKTEST_CLOCK.md)](./Core_Engines/ARCHITECTURE_BACKTEST_CLOCK.md)

## 4. 分析、绩效与通知层 (Analytics & Notification)
负责记录系统表现、展示资产曲线并向移动端发送交互预警。

* 📄 [资金绩效计算引擎 (PERFORMANCE_TRACKER.md)](./Analytics_And_Notification/PERFORMANCE_TRACKER.md)
* 📄 [多终端通知路由与网关 (NOTIFICATION_GATEWAY.md)](./Analytics_And_Notification/NOTIFICATION_GATEWAY.md)

## 5. 里程碑与规划 (Planning & Roadmap)
下一阶段的演进计划与关键功能交付时间线。

* 📄 [系统开发与迭代路线图 (ROADMAP.md)](./Planning_And_Roadmap/ROADMAP.md)

---
> 💡 **建议 Review 顺序**: `Core Architecture` -> `Data & Gateway` -> `Core Engines` -> `Analytics & Notification`

