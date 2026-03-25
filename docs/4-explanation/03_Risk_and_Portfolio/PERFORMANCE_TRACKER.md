# 【资产可视化与统计引擎设计方案】

## 1. 痛点分析

量化系统的最终目的是盈利。如果仅仅依靠券商的 App 去看总资产，我们无法剥离出“AI 自动交易”与“人工主观交易”的收益差异，也无法记录精细到分钟级的回撤情况。并且，诸如 matplotlib 这类绘图库是纯同步阻塞的，如果不加隔离直接调用，会瞬间卡死 Python 的异步主循环，导致错失行情和订单。

## 2. 核心架构：快照采样的“三级跳”

为遵守系统的“绝对解耦”和“禁止阻塞”红线，可视化引擎采用以下架构：
● 第一级：内存账本心跳 (Snapshot Publisher)：
改造 MemoryPortfolio，让其启动一个后台微线程，每隔 60 秒根据当前的现金和最新价，向总线广播一次 PortfolioSnapshotEvent。
● 第二级：低开销记录器 (CSV Async Logger)：
新增 PerformanceTracker 插件，订阅上述快照事件。收到快照后，仅做两件事：更新内存里的时间序列数组，并通过 aiofiles 或 asyncio.to_thread 异步追加写入本地的 equity_log.csv 文件，作为容灾备份。
● 第三级：盘后绘图渲染器 (Asynchronous Plotter)：
在触发系统 shutdown 或收到特定的 End-Of-Day 事件时，调用 asyncio.to_thread 将画图任务扔进独立线程池。计算最大回撤 (Max Drawdown) 和收益率，并渲染出一张暗黑主题的 .png 图片存入 reports/ 目录。
