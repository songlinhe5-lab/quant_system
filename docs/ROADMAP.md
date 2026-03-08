# 🗺️ 演进路线图 (Roadmap)

系统基础骨架已 100% 固化，未来将向真实市场与 AI 原生方向演进：

## 第一阶段：基础设施与内核骨架 (Core Foundation)

目标：搭建项目根目录结构，定义核心契约，跑通内存事件总线。

- [x] **1.1 环境初始化**：创建目录结构，初始化 requirements.txt (aiohttp, pydantic, pyyaml) 及 .env。
- [x] **1.2 内核实体定义**：在 `src/core/models.py` 定义 TickEvent, SignalEvent, OrderEvent, FillEvent (基于 Pydantic)。
- [x] **1.3 核心契约编写**：在 `src/core/ports.py` 中定义各插件的 Protocol 接口（IProvider, IRisk, IBroker 等）。
- [x] **1.4 异步总线实现**：编写 `src/core/event_bus.py`，支持基于类型的异步发布/订阅。
- [x] **单测**：编写 `test_event_bus.py`，验证事件能正确派发到多个订阅者。
- [x] **1.5 插件加载器**：实现 `src/core/registry.py`，支持根据 config.yaml 动态实例化插件并注入 context。

## 第二阶段：数据上游与感知系统 (Upstream & Perception)

目标：实现多维数据源，让系统拥有实时行情、历史回测与深度投研能力。

- [x] **2.1 模拟行情数据源 (Mock)**：开发 `src/plugins/providers/mock_provider.py` 用于基础沙盒测试与系统连通性验证。
- [x] **2.2 历史回测时光机 (CSV)**：开发 `src/plugins/providers/csv_provider.py`，支持加载真实历史分时数据，用于检验 AI 在极端行情下的决策能力。
- [x] **2.3 雅虎实时数据源 (YFinance)**：开发 `src/plugins/providers/yfinance_provider.py`，无缝接入全球股市，获取分钟级真实的实时/历史切片行情。
  - **功能描述**：无缝接入全球股市，获取分钟级真实的实时/历史切片行情。
  - **💡 架构设计核心亮点：异步总线与同步 I/O 的隔离**
    `yfinance` 库底层的网络请求是**同步阻塞**的。如果我们在微内核的异步 `async def` 函数里直接调用它，哪怕只有几百毫秒的网络延迟，也会直接卡死整个事件总线的运转，导致其他行情和交易指令排队堆积！
    因此，该数据源组件在实现上的最核心亮点是：利用了 `asyncio.to_thread`，完美地将同步的爬虫拉取操作“扔”进了后台线程池中执行。这种**线程池隔离机制**保证了无论外部网络如何卡顿，系统的主事件循环都绝不会受到阻塞，维持了系统的高并发与高可用性。
- [x] **2.4 开源投研数据源 (OpenBB)**：开发 `src/plugins/providers/openbb_provider.py`，接入 OpenBB 终端，为 AI 提供更深度的宏观、微观多维金融特征数据。
  - **💡 架构设计核心亮点：智能端点路由与持久化熔断**
    - **智能多维路由 (Capability-Based Routing)**：不同于盲目的错误重试，系统实现了基于“标的区域 (US/CN)”与“能力端点 (Quote/Historical)”的二维路由矩阵。当获取实时切片时，自动路由至 FMP/YFinance；当获取历史 K 线时，自动路由至 Polygon/AlphaVantage。这从根本上绕过了 OpenBB 底层的端点白名单限制。
    - **持久化熔断机制 (Stateful Circuit Breaker)**：开发了独立的 `openbb_router.py`。当检测到 API 返回 402 (欠费)、429 (限流) 或 403 (无权限) 等致命错误时，系统不仅能瞬间无缝降级 (如从 FMP 降级至 YFinance 兜底)，还会将失效 Provider 存入本地 JSON 状态文件，执行强制的 24小时冷却期。即便系统重启，也能记忆失效节点，彻底杜绝了无效请求造成的资源浪费与主循环阻塞。
- [x] **2.5 数据防腐层 (ACL)**：在 Provider 内部实现 Pydantic 校验，过滤异常 Tick 值（如 Volume=0 或 Price<=0 自动拦截丢弃）。
- [x] **单测**：验证数据源在网络断开时能正确抛出异常并触发重连机制。
- [x] **2.6 全局时钟体系 (Time Clocks)**：实现 `src/plugins/time_clocks/`，彻底解决“时空错配”问题。开发 `simulated_clock.py` 驱动历史回测快进，开发 `realtime_clock.py` 驱动物理世界实盘。
- [x] **2.7 高可用美股实盘网关 (US Market Gateway)**：开发 `src/plugins/providers/us_market_gateway.py`，彻底贯彻“投研与执行物理隔离”的双轨制架构。
  - **💡 架构设计核心亮点：流式优先与瀑布降级 (Streaming & Fallback)**
    抛弃沉重的同步框架，采用纯异步 aiohttp 构建双引擎。主引擎利用 Alpaca/Tiingo 建立 WebSocket 长连接，实现毫秒级 Tick 流推送；备用引擎利用 Finnhub (REST) 与 yfinance (Scraper) 形成责任链。当流式连接异常时，状态锁 ws_active 瞬间释放，无缝激活高频轮询兜底，实现真正的极客级高可用。
- [x] **2.8 极速港股高可用网关 (HK Market Gateway)**：开发 `src/plugins/providers/hk_market_gateway.py`，构建面向 LV2 深度行情的“全天候”数据泵。
  - **💡 架构设计核心亮点：跨界并发桥接与三级降落伞阵列 (Cross-Thread Bridging & Triple-Parachute Array)**
    突破常规 Python 纯异步的局限，主引擎直连富途 OpenD (C++ 底层线程池)，通过 call_soon_threadsafe 构筑出教科书级别的跨线程安全投递桥梁，实现 LV2 毫秒级行情向主事件循环的“零阻塞穿透”。面对极端网络断流，系统内置“指数退避状态机 (Exponential Backoff)”，在动态拉长重连间隔以防封锁的同时，瞬间无缝降级至双重 REST 兜底防线——先触发 AKShare 的全市场切片快照进行高频压制，若遇全网阻断则触发 yfinance 进行终端刮削。配合底层隐式的异构标的自动翻译引擎 (如 HK.00700 ↔ 00700 ↔ 0700.HK 无感切换)，打造出真正意义上的工业级高并发与极客级容灾架构。
- [ ] **2.9 (NEW) 全局数据网关 (Data Gateway) 重构**：基于 config.yaml 实现“二维路由矩阵”。将当前分散的 Provider 实例统一收拢至 Gateway 调度，支持根据资产类别 (US/CN/Crypto) 和场景 (Quote/Historical) 动态分发请求。

## 第三阶段：账本闭环与执行结果跟踪 (Ledger & Execution Closed-loops)

- [x] **3.1 记账本实现**：开发 `src/plugins/portfolio/mem_portfolio.py`，记录持仓与可用资金。
- [x] **3.2 账户状态绝对同步 (Account & Position Sync)**
  - **目标**：消除“本地幻觉账本”，实现系统状态与券商后端的强制对齐。
  - **任务**：在 `FutuBroker` 启动阶段，增加主动查询逻辑。通过富途 API (`accinfo_query`, `position_list_query`) 拉取模拟账户的真实可用资金 (Cash) 和真实持仓明细 (Positions)。
  - **总线对接**：构造 `SyncEvent`，将富途的真实账本数据广播给 `MemoryPortfolio` 和 `SimpleRisk`，作为风控和资金管理的“绝对真理锚点”。重启系统再也不怕状态丢失。
- [x] **3.3 异步成交回报解析与推送 (Order Fill & Deal Listener)**
  - **目标**：解决“只发单不确认”的开环问题，精准捕获交易结果与磨损。
  - **任务**：在 `FutuBroker` 中继承并实现富途的 `TradeOrderHandler` 和 `TradeDealHandler` 回调类。跨线程安全地拦截来自富途 C++ 底层的订单状态更新与成交明细（包含精确的成交均价、成交数量）。
  - **总线对接**：将底层的成交回执转换为系统标准的 `FillEvent`，并推入 `EventBus`。
- [x] **3.4 包含费率模型的动态账本处理 (Portfolio Fee Processing)**
  - **目标**：精确记录滑点和交易摩擦成本（印花税、平台费、佣金）。
  - **任务**：升级 `MemoryPortfolio`。当其接收到 `FillEvent` 时，不仅要处理头寸的增减，还要内置一套基础的费率估算模型（或直接提取富途返回的费率字段），在虚拟资金池中精准扣除摩擦成本，打印极其详尽的“单笔交易结算单 (Trade Settlement Statement)”日志。

## 第四阶段：风控防火墙、高阶风控、容灾与可视化体系 (Defensive Systems & Advanced Risk & Analytics)

- [ ] **4.1 全局熔断插件**：实现 `src/plugins/system/kill_switch.py`，支持手动或异常自动停止交易。
- [x] **4.2 基础风控插件**：实现 `src/plugins/risk/simple_risk.py`。
- [ ] **规则 A**：单票仓位上限拦截。
- [ ] **规则 B**：账户总回撤阈值拦截。
- [ ] **单测**：构造超额买入信号，验证 Risk 插件能否正确拦截并阻止 OrderEvent 生成。
- [x] **4.3 盘后结算与资产可视化引擎 (Performance Tracker & Equity Curve)**
  - **目标**：为冰冷的日志赋予直观的视觉反馈，计算系统核心策略指标。
  - **任务**：开发 `PerformanceTracker` 插件。基于系统总线定时采集资产净值 (NAV) 快照，支持异步持久化到 CSV。在每日收盘或系统安全退出时，利用 `matplotlib` (通过线程池防阻塞) 绘制赛博朋克风的资产曲线，并计算夏普比率、最大回撤等核心数据。
- [x] **4.4 进阶风控防火墙 (Advanced Risk Engine)**
  - **目标**：在基础的“防裸卖空”之上，建立防弹级的资金保护壳。
  - **任务**：升级 `SimpleRisk`，实现“单日最大回撤强制拔网线锁”、“单一标的极值仓位锁 (Position Sizing)”以及“防高频发单冷却锁”，防止大模型因极端行情产生“抽风式”连续下单。
- [x] **4.5 孤儿挂单回收系统 (Orphan Orders Recovery)**
  - **目标**：彻底消除由于断电、网络崩溃导致的本地状态与券商挂单不同步。
  - **任务**：在 `FutuBroker` 启动阶段，通过 API 全量拉取当前活跃的未成交订单 (`order_list_query`)，重新构建本地的资金/持仓冻结状态，并在总线中恢复这些订单的生命周期追踪。

## 第五阶段：交易分析大脑 (AI & Strategy Brain)

目标：实现逻辑决策层，将 Tick 转化为 Signal。

- [x] **5.1 传统信号转换器**：实现一个基于双均线或 RSI 的简单 Strategy 插件，验证整链路流转。
- [ ] **5.2 AI Agent 引擎**：开发 `src/plugins/ai_agents/llm_decision.py`，成功唤醒 AI 量化大脑，并在收到指定数量 Tick 后触发深度推理。
- [x] **5.3 深度特征工程 (Feature Engineering)**：将原始价格序列升级为包含 SMA 均线多空状态、区间收益率、成交量异动 (Volume Spike) 的高密度特征图谱，大幅提升 AI 决策胜率。
- [ ] **5.4 AI Skill 工具箱**：实现 `src/plugins/ai_skills/`，为 AI 提供查行情、查持仓的原子化能力。
- [ ] **5.5 决策血缘审计**：实现 `src/plugins/observers/auditor.py`，将 AI 的推理过程（Prompt）与最终订单关联存储。
- [ ] **集成测试**：从真实行情获取开始，模拟 AI 思考 -> 产出信号 -> 通过风控 -> 生成订单的全流程 (已通过 HOLD 逻辑验证)。

## 第六阶段：执行端与实盘打通 (Execution & Deployment)

目标：对接真实券商 API，完成闭环。

- [x] **6.1 模拟执行器**：实现 `src/plugins/brokers/sim_broker.py`，模拟撮合滑点和佣金。
- [x] **6.2 富途网关接入**：开发 `src/plugins/brokers/futu_broker.py`，对接 FutuOpenD 接口。
  - TODO: 实现基于 WebSocket 的高频 Tick 推送订阅。
  - TODO: 开发额度管理模块，将核心 watch_list 注册至富途，超额标的交由 OpenBB 轮询兜底。(暂不用OpenBB，超重度)
- [x] **6.3 生产级系统守护**：编写 Linux Systemd 守护进程 (futu.service)，实现底层网关的开机自启与崩溃自动拉起。
- [x] **6.4 实盘点火与风控解锁**：修正 FutuOpenD.xml 的 login_pwd_md5，前台裸跑验证以解除富途新设备锁。
- [x] **6.5 生产环境部署**：编写 main.py 启动脚本，配置系统服务 (Systemd) 实现故障自启动。
- [x] **6.6 移动端战略指挥室 (Notification Gateway)**
目标：打破物理屏幕限制，实现关键交易动作和系统状态的移动端实时触达。
任务：开发 NotificationProvider 插件，基于 aiohttp 实现全异步的 Webhook 推送引擎。接入钉钉/飞书/企业微信或 Telegram Bot。当系统发生真实成交 (Fill)、风控致命拦截、或盘后生成资产曲线图时，将精美的战报直接推送到手机终端。
- [x] **6.7 账本与行情持久化 (Database Persistence)**
目标：解决系统重启后的状态断层，积累属于自己的 AI 交易大数据集。
任务：引入 SQLite (或 PostgreSQL)，将 Tick 行情切片、AI 决策逻辑链、订单流与资金流水全部结构化落盘。
- [ ] **6.8 美股时区拓展 (US Market Expansion)**
目标：打造 24 小时无休止的全球化交易引擎。
任务：激活 US_MARKET_GATEWAY_ARCH.md 预留架构，为系统注入时区感知逻辑，对接富途美股交易上下文，实现夜间自动切换纳斯达克交易员模式。

## 第七阶段：实盘演习与云端登月 (Live Simulation & Cloud Deployment)

- [x] **7.1 (NEW) 物理记忆热机引擎 (Memory Warm-up)**
  - **状态**：✅ 完成。开机瞬间自动拉取底层历史 K 线，完美消除盘中重启后的 AI 认知盲区。
- [x] **7.2 真实行情源接管 (Real Quote Subscription)**
  - **状态**：✅ 完成。已开发 `FutuQuoteProvider`，通过底层 C++ 隧道实现毫秒级真实 Tick 监听，并完美融入事件总线。
- [x] **7.3 防吸费智能生物钟引擎 (Smart Market Scheduler)** *(当前可选路线 B)*
  - **目标**：防止 AI 在休市期间产生无效推理，保护 API 余额。
  - **任务**：向 `RealTimeClock` 注入港股 (09:30-16:00) 与美股的真实作息表，休市期强制切断推理引擎的唤醒脉冲。
- [x] **7.4 云端不乱不死部署 (Daemon & Resilience)** *(当前可选路线 A)*
  - **目标**：实现 24 小时无人值守的印钞机模式。
  - **任务**：在 Linux VPS 上编写 `systemd` 或 `pm2` 守护进程，实现进程崩溃秒级拉起，并确保底层日志静默切割。
- [-] **7.5 纳斯达克双轨引擎 (US Market Expansion)**
  - **状态**：⏸️ 挂起。受限于富途 OpenAPI 美股权限壁垒，目前单点突破港股，后续视权限解锁情况重启。

## 第八阶段：高阶多因子引擎与截面分析 (WorldQuant 101 Alphas)

目标：突破单资产时序分析的局限，构建全市场横截面数据流，并整合工业级量化因子库，实现“传统多因子+大模型”的终极融合。

- [ ] **8.1 全市场截面数据流 (Cross-Sectional Data Bus)**：将数据总线从“单只股票的 Tick 推送”升级为“全市场多标的的截面 Bar 快照”，为截面排名提供数据基础。
- [ ] **8.2 矩阵级因子计算引擎 (Matrix Factor Library)**：基于 Numpy/Pandas 实现论文中的 rank(), delay(), correlation() 等跨资产、跨时序的高阶矩阵算子。
- [ ] **8.3 101 Alphas 因子池整合 (WorldQuant 101 Integration)**：将 Zura Kakushadze 论文《101 Formulaic Alphas》中的 101 个真实量化公式逐一硬编码为纯函数，结合基本面另类数据（市值、行业分类等）实现每日自动批量计算。
- [ ] **8.4 因子降维与大模型融合 (Factor-AI Fusion)**：由于 LLM 无法直接理解海量微弱 Alpha 数值的物理意义，需将 101 个因子的输出通过主成分分析（PCA）等降维技术，提炼出“大盘情绪”、“行业轮动强度”等具备明确金融语义的高维特征，输入给 AI 基金经理做最终决策。

-----------

"架构的本质是控制复杂度，而在量化交易中，最优雅的控制是让每一行代码只做它该做的事。" —— Quant Engine Design Philosophy
