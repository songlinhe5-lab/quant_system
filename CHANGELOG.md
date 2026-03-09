# 📓 Quant Empire 更新日志

所有关于本项目的重要变更将记录在此文件中。

## [0.3.0] - 2026-03-10 "Genesis"

### Added

AI 决策闭环：正式激活 on_tick 逻辑，对接 DeepSeek/Claude API 实现推理引擎。

特征工程库：内置常用量化指标（MACD, RSI, Bollinger Bands）的流式计算。

向量检索记忆：利用 sqlite-vec 开启 AI 盘后复盘与经验检索功能。

### Changed

### Fixed

## [0.2.0] - 2026-03-09 "Genesis"

### Added

- 🚀 核心里程碑 (Core Milestones)
架构范式转移：全面转向 事件驱动架构 (EDA) 与 控制反转 (IoC)。系统从同步线性执行演进为完全异步的分布式拓扑。

多维数据源闭环：实现了从“历史 K 线补齐”到“实时量价推送”再到“舆情资讯抓取”的全链路数据供给。

- 🏠 基础设施 (Infrastructure)
PluginRegistry v2.0：引入自发现机制，插件无需硬编码挂载，通过遍历 SystemContext 自动识别契约。

SystemContext 升级：确立“单点真理”原则，全局配置与运行时插件花名册统一收口。

异步数据库引擎：基于 aiosqlite 实现了 AI 决策记忆 (ai_decision_memory) 与资产账本的异步持久化落盘。

平滑关机序列：实现了 SIGINT (Ctrl+C) 信号拦截，确保在退出时所有券商连接、数据库句柄、内存账本均能安全闭合。

- 📡 数据接入层 (Providers)
FutuStreamProvider：

跨线程桥接：利用 loop.call_soon_threadsafe 攻克了 C++ 底层回调与 Python asyncio 线程不兼容的难题。

属性注入：采用“外部注入”绕过富途 SDK 脆弱的 __init__ 析构陷阱。

FutuHistoricalProvider：

深度穿梭逻辑：支持多页翻页拉取，并内置 asyncio.sleep 防护机制，优雅绕过富途 API 的高频限频熔断。

前复权支持：强制使用 AuType.QFQ 确保量化特征的一致性。

AKShareNewsProvider：

舆情雷达：实现了针对 watch_list 标的的实时新闻轮询抓取，为 AI 决策注入非结构化语义特征。

- 🚦 路由与策略 (Routing & Strategy)
MarketDataGateway：充当系统数据中枢，支持 IStreamingProvider、IHistoricalProvider 和 INewsProvider 的动态发现与请求路由。

AIAgentStrategy (热机版)：

特征引擎预热：启动自动触发历史 K 线补齐请求。

内存预分配：在 __init__ 阶段根据全局 watch_list 完成所有状态槽位的初始化，彻底消除运行时 KeyError。

### Changed

- 🛡️ 风控与执行 (Risk & Broker)
FutuBroker 鲁棒性增强：实现了“孤儿挂单回收”功能，在系统重启时自动检索并接管券商端的游离订单。

SimpleRisk 升级：完善了高频锁、回撤锁、仓位锁等多维度的防火墙监控。

### Fixed

- 🐛 修复与优化 (Fixes & Optimization)
修复了 DataFrame 解析时 empty 属性访问报错的 Bug。

通过 typing.cast 解决了 Pylance 对 Pandas 动态返回值的静态检查报错。

优化了 config.yaml 结构，将标的池统一收缩至 system.watch_list。

## [0.1.0] - 2026-03-08 "Genesis"
### Added
- **内核层**：基于 asyncio 的异步事件总线 (EventBus)，支持跨线程安全投递。
- **感知层**：FutuOpenD C++ 隧道实时行情接入，毫秒级 Tick 监听。

- **感知层**：物理记忆热机引擎，支持启动时自动填充历史 K 线窗口。
- **风控层**：SimpleRisk 防火墙，内置高频冷却锁与仓位硬拦截。
- **账本层**：动态影子账本 (Portfolio) 与券商账本自动同步 (Account Sync)。
- **AI 策略**：基于 LLM 的意图解析引擎与深度特征工程模块。
- **运维层**：Streamlit 全息监控大屏 (Dashboard)，支持资产曲线与 AI 思维链实时渲染。
- **运维层**：Systemd 守护进程与基于 Rsync 的 `deploy.sh` 闪电发布脚本。
- **通知层**：飞书/钉钉富文本通知网关，支持成交回报与系统状态推送。

### Changed
- 优化了数据持久化逻辑，从普通文本升级为带 WAL 模式的 SQLite 数据库。
- 改进了通知网关的安全校验机制，解决了关键词拦截导致的消息丢失问题。

### Fixed
- 修复了 VPS 云端部署时时区不一致导致的日志偏移问题。
- 修复了 Dashboard 读取 SQLite 时由于路径相对性导致的挂载失败。

---

"架构的本质是控制复杂度，而在量化交易中，最优雅的控制是让每一行代码只做它该做的事。"