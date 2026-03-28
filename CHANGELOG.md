# 📓 Quant Empire 更新日志

所有关于本项目的重要变更将记录在此文件中。

## [0.8.0] - 2026-03-28 "Genesis"

### ✨ 新增功能 (Added)
工业级风控升级方案落地：全面引入基于波动的自适应风控防线，包含单日并发 50% 资金触线的物理熔断机制。

智能订单路由 (Smart Order Router, SOR)：新增高级订单拆分与路由引擎，增强实盘交割的隐蔽性与成交率。

RAG 神经复盘与自我进化 (The Ouroboros Loop)：赋予系统“灵魂的觉醒”，AI 大脑现在支持基于物理盈亏回测的真实闭环反思与探员权重自动进化。

加密货币兼容 (Crypto Support)：全面支持 BTC 等加密货币的行情获取与交易逻辑，订单 quantity 底层单位已重构为 float 以支持碎股/小数交易。

I18N 双语引擎支持：Prompt 全面支持双语切换能力，针对 DeepSeek 模型进行了深度的中文 Prompt 优化。

全新高阶研判工具矩阵：

宏观指标：新增原油（通胀/战争指标）和 VIX（恐慌指数）监控。

暗池与机构足迹 (Dark Pools & Institutional Footprints)。

衍生品与期权大单 (Derivatives & Unusual Options)。

供应链与资产联动套利 (Supply Chain & Pairs Trading)。

港股特色：新增针对港股券商的盘口摆盘分析功能。

开发与基建支持：新增完整的单元测试框架与用例、RSI 测试脚本，并补充了 pandas_ta 依赖及系统文档 (docs)。

### 🛠️ 架构与逻辑优化 (Changed)
宏观共振雷达升级 (3-Sigma Z-Score)：摒弃了粗暴的固定百分比阈值，引入 Z-Score 动态阈值物理模型。通过拉取过去 30 天历史数据计算标准差，使用多语种向 AI 汇报“极度异常”或“正常波动”。

新闻处理降维打击 (极速提纯)：将昂贵的大模型单篇阅读逻辑，降维重构为**“大模型生成字典 ➔ 本地极速物理匹配”**，并增加 async_ttl_cache 高并发防熔断锁，大幅降低 API 调用成本。

特征引擎与技术面降维 (MTF Hierarchy)：重构了四级趋势层级树，补齐 MA50/MA200 长期均线。强制要求均值回归和突破探员对齐降维标签，彻底杜绝下降通道中“死猫反弹”被误判为“强势突破”的致命失误。

替代数据工具 (Alternative Tools) 算法纠偏：

逼空扫描仪：强制加入融券费率 (Borrow Fee)，费率 < 2% 时直接触发逼空幻觉警告，防止盲目追高。

内部人交易：实现法证级清洗，严格区分 SEC Form 4 的交易代码 (P/S/M/A)，精准拦截期权行权带来的“净买入幻觉”，并对 10b5-1 预定计划实行权重降级。

期权链研判：加入时间与价差物理锁（剔除 DTE<3 及高 Spread 废单），引入真实成交量加权的 VW-IV，并增加了深套盘的“备兑卖出 (Yield Generation)”穿透识别。

微服务架构重构：

将臃肿的 AIAgentStrategy 彻底拆分为四个核心职能组件。

将 Futu 和 Finnhub 重构为单例 (Singleton) Client，移除老旧的 hk/us_market_provider 冗余架构。

调整并优化了 agents 和 tools 的代码目录结构。

API 与拉取策略优化：大幅缩短 Finnhub 历史拉取时间窗口（限制在 6-12 小时内），并在大模型翻译循环中注入 asyncio.sleep，防范并发超载与 429 报错。

### 🐛 问题修复 (Fixed)
致命逻辑与 AI 幻觉阻断：

做多逻辑短路：修复了 CIO 探员在持仓为 0 时仍输出 SELL 的致命逻辑漏洞，定下“空仓必 HOLD”的物理铁律。

字串误杀与泛滥匹配：修复了 AI 提取关键字过于宽泛（如“AI”、“芯片”）导致的新闻无差别误杀，加入严格的空字符串与短词阻断。

过度尽责引起的 VETO 滥用：修复了因工具字典键值缺失（如 mr_adv_nuke、oo_bias_neutral）引发 KeyError，进而导致 AI 顶级风控官恐慌性触发 <VETO_EXECUTED> 的全域瘫痪漏洞。

交易与结算稳定性 (SOR & Risk Pipeline)：

SOR 双花陷阱 (Race Condition)：修复了智能拆单在异步休眠期间因底层 FillEvent 状态变更导致错误计算剩余数量，进而产生同一笔残单被双重发射（追单）的致命隐患。

交易同步：修复了单笔成交后未触发对账、结算未同步 Futu 订单、以及幽灵仓位（Ghost Position）残留的问题。

修复了 Futu 挂限价单的执行错误，以及 KellyPositionSizer 的差额建仓计算问题。

算力黑洞与性能调优 (CPU & Memory)：

HTML 解析风暴：修复了 YFinance earnings_dates 在后台线程偷偷调用 BeautifulSoup 疯狂爬取 HTML 导致的 CPU 满载假死问题。

JSON/Pandas 重载：修复了历史 K 线大规模反序列化与 DataFrame 拼接引起的算力黑洞。

数据库 Locked 问题：在底层 SQLite 连接处增加 timeout=15.0，让瞬间涌入的高并发写入请求自动排队，彻底消除数据库锁死。

内存泄漏：修复了事件总线因缺失 unsubscribe 导致的隐性内存泄漏，增加了内存膨胀检测并落实局部结构回收。

网络与数据源健壮性：

修复了因 Nginx 反代强断或大模型服务端网络抖动造成的穿透性崩溃。

拦截了对港股标的（包含 HK.）发起无效 YFinance 新闻请求引发的 HTTP 404 错误。

修复了 YFinance K 线精度丢失以及由此引发的 RSI(14) 算子失真问题。

解决了重复新闻绕过缓存，导致 Akshare/Finnhub 接口与 AI 门卫疯狂燃烧无用 Token 的问题。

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