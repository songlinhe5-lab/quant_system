# 🚀 AI-Native Quant Framework (智能量化交易中台)

基于 Python 3.10+ 与 微内核架构 (Microkernel Architecture) 打造的工业级、全异步事件驱动量化交易框架。

本框架秉持“极度解耦”与“核心防腐”的设计哲学。内核仅负责标准的总线调度与上下文管理，所有业务逻辑（包括数据源、风控、策略决策、订单执行）均作为独立沙盒插件，通过 config.yaml 动态反射装配，实现热插拔与零侵入扩展。

## ✨ 核心特性 (Core Features)

🔌 微内核与动态装配 (Plugin Registry)：系统内核与业务代码物理隔离。通过 YAML 配置一键切换回测引擎（Mock）与实盘网关，无需修改一行底层代码。

⚡ 全异步事件总线 (Async EventBus)：基于 asyncio 构建的非阻塞事件分发中枢。毫秒级流转 Tick -> Signal -> Order -> Fill 完整交易生命周期。

🛡️ 强类型防腐层 (Pydantic Models)：采用鸭子类型接口（Ports）与 Pydantic 实体模型，拦截脏数据，杜绝动态语言在极高频交易中的类型异常。

🚦 独立风控防火墙 (Risk Gateway)：策略层仅拥有“交易意图”的建议权，所有订单必须经过具有“一票否决权”的风控中心审查拦截。

🧠 AI 智能体原生支持 (LLM Ready)：架构设计天然契合大语言模型（LLM）的思维链（CoT）。策略大脑可随时从传统的数理均线无缝切换为大语言模型 API 驱动的智能体。

## 🏗️ 架构拓扑 (Architecture Topology)

系统严格遵循依赖倒置原则，外部组件统一遵守 src/core/ports.py 中的接口法典。

```代码段
graph TD
    classDef core fill:#1E293B,stroke:#3B82F6,stroke-width:2px,color:#F8FAFC,rx:10,ry:10
    classDef plugin fill:#F8FAFC,stroke:#94A3B8,stroke-width:2px,stroke-dasharray: 5 5,color:#334155,rx:10,ry:10

    subgraph Core [🛡️ 内核层 - 绝对禁区]
        EB(((⚡ EventBus\n异步事件总线)))
        CTX[(🧮 SystemContext\n统一账本与时钟)]
    end

    subgraph Plugins [🧩 插件生态层 - 业务沙盒区]
        P[📡 Providers\n行情数据源]
        S[🧠 Strategies\n策略/AI大脑]
        R{🚨 Risk\n风控拦截器}
        B[🏦 Brokers\n券商实盘通道]
        PORT[📊 Portfolio\n盯市与记账本]
    end

    %% 事件流转脉络
    P == 1. 抛出 TickEvent ==> EB
    EB -. 派发 Tick .-> S
    EB -. 派发 Tick盯市 .-> PORT
    
    S == 2. 思考后抛出 SignalEvent ==> EB
    EB -. 派发 Signal .-> R
    
    R == 3. 审核放行 OrderEvent ==> EB
    EB -. 派发 Order .-> B
    
    B == 4. 撮合/执行后抛出 FillEvent ==> EB
    EB -. 派发 Fill同步资金 .-> PORT

    class Core core
    class Plugins plugin
```

## 📂 工程目录结构 (Project Layout)

```Plaintext
quant_system/
├── src/
│   ├── core/                  # 内核禁区 (禁止在此写具体业务)
│   │   ├── context.py         # 全局上下文与熔断开关
│   │   ├── event_bus.py       # 异步事件分发神经中枢
│   │   ├── models.py          # 标准实体 (Tick, Signal, Order, Fill)
│   │   ├── ports.py           # 鸭子类型接口契约 (IProvider, IBroker...)
│   │   └── registry.py        # 动态反射与依赖注入加载器
│   │
│   └── plugins/               # 业务插件区 (可无限扩展)
│       ├── providers/         # 数据源 (Yahoo, Mock, 实时行情等)
│       ├── strategies/        # 策略大脑 (双均线, AI Agents等)
│       ├── risk/              # 风控规则引擎 (单笔限额, 熔断等)
│       ├── brokers/           # 订单执行 (模拟撮合, 真实券商网关等)
│       ├── portfolio/         # 资产管理 (内存记账, 盈亏分析等)
│       └── time_clocks/       # 时钟发生器 (实盘时钟, 回测快进时钟)
│
├── tests/                     # Pytest 单元与链路测试
├── main.py                    # 系统点火与主循环入口
├── config.yaml                # 核心装配图纸
└── requirements.txt           # 生产级依赖清单
```

## 🚀 快速启动 (Quick Start)

### 1. 环境准备

推荐使用虚拟环境进行隔离部署。系统要求 Python 3.10 或更高版本。

```Bash
# 创建虚拟环境
python3 -m venv .venv

# 激活你的虚拟环境
source .venv/bin/activate

# 安装核心依赖
pip install -r requirements.txt
```

### 2. 配置组装图纸

在项目根目录调整 config.yaml。你可以通过注释掉特定插件，实现功能的随时降级或热替换。

```YAML
active_plugins:
  providers:
    - "src.plugins.providers.mock_provider.MockProvider"
  time_clocks:
    - "src.plugins.time_clocks.realtime_clock.RealTimeClock"
  portfolio:
    - "src.plugins.portfolio.mem_portfolio.MemoryPortfolio"
  risk:
    - "src.plugins.risk.simple_risk.SimpleRisk"
  strategies:
    - "src.plugins.strategies.dual_ma_strategy.DualMAStrategy"
  brokers:
    - "src.plugins.brokers.sim_broker.SimBroker"

strategy_params:
  watch_list: ["AAPL", "TSLA", "NVDA", "GOOGL"]
  poll_interval: 1
```

### 3. 一键点火

```Bash
# 确保在项目根目录执行
export PYTHONPATH=$PYTHONPATH:.
python main.py
```
启动后，你将在控制台观察到从行情抓取、指标计算、风控审查到模拟成交、账本资金变动的完整全链路毫秒级日志。

## 🗺️ 演进路线图 (Roadmap)

系统基础骨架已 100% 固化，未来将向真实市场与 AI 原生方向演进：

### 第一阶段：基础设施与内核骨架 (Core Foundation)

目标：搭建项目根目录结构，定义核心契约，跑通内存事件总线。

[x] 1.1 环境初始化：创建目录结构，初始化 requirements.txt (aiohttp, pydantic, pyyaml) 及 .env。

[x] 1.2 内核实体定义：在 src/core/models.py 定义 TickEvent, SignalEvent, OrderEvent, FillEvent (基于 Pydantic)。

[x] 1.3 核心契约编写：在 src/core/ports.py 中定义各插件的 Protocol 接口（IProvider, IRisk, IBroker 等）。

[x] 1.4 异步总线实现：编写 src/core/event_bus.py，支持基于类型的异步发布/订阅。

[x] 单测：编写 test_event_bus.py，验证事件能正确派发到多个订阅者。

[x] 1.5 插件加载器：实现 src/core/registry.py，支持根据 config.yaml 动态实例化插件并注入 context。

### 第二阶段：数据上游与感知系统 (Upstream & Perception)

目标：实现多维数据源，让系统拥有实时行情、历史回测与深度投研能力。

[x] 2.1 模拟行情数据源 (Mock)：开发 src/plugins/providers/mock_provider.py 用于基础沙盒测试与系统连通性验证。

[x] 2.2 历史回测时光机 (CSV)：开发 src/plugins/providers/csv_provider.py，支持加载真实历史分时数据，用于检验 AI 在极端行情下的决策能力。

[x] 2.3 雅虎实时数据源 (YFinance)：开发 src/plugins/providers/yfinance_provider.py，无缝接入全球股市，获取分钟级真实的实时/历史切片行情。

**功能描述**：无缝接入全球股市，获取分钟级真实的实时/历史切片行情。

**💡 架构设计核心亮点：异步总线与同步 I/O 的隔离**
`yfinance` 库底层的网络请求是**同步阻塞**的。如果我们在微内核的异步 `async def` 函数里直接调用它，哪怕只有几百毫秒的网络延迟，也会直接卡死整个事件总线的运转，导致其他行情和交易指令排队堆积！

因此，该数据源组件在实现上的最核心亮点是：利用了 `asyncio.to_thread`，完美地将同步的爬虫拉取操作“扔”进了后台线程池中执行。这种**线程池隔离机制**保证了无论外部网络如何卡顿，系统的主事件循环都绝不会受到阻塞，维持了系统的高并发与高可用性。

[x] 2.4 开源投研数据源 (OpenBB)：开发 src/plugins/providers/openbb_provider.py，接入 OpenBB 终端，为 AI 提供更深度的宏观、微观多维金融特征数据。

💡 架构设计核心亮点：智能端点路由与持久化熔断

智能多维路由 (Capability-Based Routing)：不同于盲目的错误重试，系统实现了基于“标的区域 (US/CN)”与“能力端点 (Quote/Historical)”的二维路由矩阵。当获取实时切片时，自动路由至 FMP/YFinance；当获取历史 K 线时，自动路由至 Polygon/AlphaVantage。这从根本上绕过了 OpenBB 底层的端点白名单限制。

持久化熔断机制 (Stateful Circuit Breaker)：开发了独立的 openbb_router.py。当检测到 API 返回 402 (欠费)、429 (限流) 或 403 (无权限) 等致命错误时，系统不仅能瞬间无缝降级 (如从 FMP 降级至 YFinance 兜底)，还会将失效 Provider 存入本地 JSON 状态文件，执行强制的 24小时冷却期。即便系统重启，也能记忆失效节点，彻底杜绝了无效请求造成的资源浪费与主循环阻塞。

[x] 2.5 数据防腐层 (ACL)：在 Provider 内部实现 Pydantic 校验，过滤异常 Tick 值（如 Volume=0 或 Price<=0 自动拦截丢弃）。

[x] 单测：验证数据源在网络断开时能正确抛出异常并触发重连机制。

[x] 2.6 全局时钟体系 (Time Clocks)：实现 src/plugins/time_clocks/，彻底解决“时空错配”问题。开发 simulated_clock.py 驱动历史回测快进，开发 realtime_clock.py 驱动物理世界实盘。

[x] 2.7 高可用美股实盘网关 (US Market Gateway)：开发 src/plugins/providers/us_market_gateway.py，彻底贯彻“投研与执行物理隔离”的双轨制架构。
💡 架构设计核心亮点：流式优先与瀑布降级 (Streaming & Fallback)
抛弃沉重的同步框架，采用纯异步 aiohttp 构建双引擎。主引擎利用 Alpaca/Tiingo 建立 WebSocket 长连接，实现毫秒级 Tick 流推送；备用引擎利用 Finnhub (REST) 与 yfinance (Scraper) 形成责任链。当流式连接异常时，状态锁 ws_active 瞬间释放，无缝激活高频轮询兜底，实现真正的极客级高可用。

[x] 2.8 极速港股高可用网关 (HK Market Gateway)：开发 src/plugins/providers/hk_market_gateway.py，构建面向 LV2 深度行情的“全天候”数据泵。

💡 架构设计核心亮点：跨界并发桥接与三级降落伞阵列 (Cross-Thread Bridging & Triple-Parachute Array)

突破常规 Python 纯异步的局限，主引擎直连富途 OpenD (C++ 底层线程池)，通过 call_soon_threadsafe 构筑出教科书级别的跨线程安全投递桥梁，实现 LV2 毫秒级行情向主事件循环的“零阻塞穿透”。面对极端网络断流，系统内置“指数退避状态机 (Exponential Backoff)”，在动态拉长重连间隔以防封锁的同时，瞬间无缝降级至双重 REST 兜底防线——先触发 AKShare 的全市场切片快照进行高频压制，若遇全网阻断则触发 yfinance 进行终端刮削。配合底层隐式的异构标的自动翻译引擎 (如 HK.00700 ↔ 00700 ↔ 0700.HK 无感切换)，打造出真正意义上的工业级高并发与极客级容灾架构。

[ ] 2.9 (NEW) 全局数据网关 (Data Gateway) 重构：基于 config.yaml 实现“二维路由矩阵”。将当前分散的 Provider 实例统一收拢至 Gateway 调度，支持根据资产类别 (US/CN/Crypto) 和场景 (Quote/Historical) 动态分发请求。

### 第三阶段：风控防火墙与记账本 (Defensive Systems)

目标：在订单发出前，先建立“最后一道防线”。

[x] 3.1 记账本实现：开发 src/plugins/portfolio/mem_portfolio.py，记录持仓与可用资金。

[ ] 3.2 全局熔断插件：实现 src/plugins/system/kill_switch.py，支持手动或异常自动停止交易。

[x] 3.3 基础风控插件：实现 src/plugins/risk/simple_risk.py。

[ ] 规则 A：单票仓位上限拦截。

[ ] 规则 B：账户总回撤阈值拦截。

[ ] 单测：构造超额买入信号，验证 Risk 插件能否正确拦截并阻止 OrderEvent 生成。

### 第四阶段：交易分析大脑 (AI & Strategy Brain)

目标：实现逻辑决策层，将 Tick 转化为 Signal。

[x] 4.1 传统信号转换器：实现一个基于双均线或 RSI 的简单 Strategy 插件，验证整链路流转。

[ ] 4.2 AI Agent 引擎：开发 src/plugins/ai_agents/llm_decision.py，成功唤醒 AI 量化大脑，并在收到指定数量 Tick 后触发深度推理。

[x] 4.3 深度特征工程 (Feature Engineering)：将原始价格序列升级为包含 SMA 均线多空状态、区间收益率、成交量异动 (Volume Spike) 的高密度特征图谱，大幅提升 AI 决策胜率。

[ ] 4.4 AI Skill 工具箱：实现 src/plugins/ai_skills/，为 AI 提供查行情、查持仓的原子化能力。

[ ] 4.5 决策血缘审计：实现 src/plugins/observers/auditor.py，将 AI 的推理过程（Prompt）与最终订单关联存储。

[ ] 集成测试：从真实行情获取开始，模拟 AI 思考 -> 产出信号 -> 通过风控 -> 生成订单的全流程 (已通过 HOLD 逻辑验证)。

### 第五阶段：执行端与实盘打通 (Execution & Deployment)

目标：对接真实券商 API，完成闭环。

[x] 5.1 模拟执行器：实现 src/plugins/brokers/sim_broker.py，模拟撮合滑点和佣金。

[ ] 5.2 富途网关接入：开发 src/plugins/brokers/futu_broker.py，对接 FutuOpenD 接口。
- TODO: 实现基于 WebSocket 的高频 Tick 推送订阅。
- TODO: 开发额度管理模块，将核心 watch_list 注册至富途，超额标的交由 OpenBB 轮询兜底。

[x] 5.3 生产级系统守护：编写 Linux Systemd 守护进程 (futu.service)，实现底层网关的开机自启与崩溃自动拉起。

[x] 5.4 实盘点火与风控解锁：修正 FutuOpenD.xml 的 login_pwd_md5，前台裸跑验证以解除富途新设备锁。

[x] 5.5 生产环境部署：编写 main.py 启动脚本，配置系统服务 (Systemd) 实现故障自启动。

[ ] 5.6 无人值守监控：对接 Telegram/微信通知插件，实时上报 FillEvent 和 Risk 拦截日志。

### 第六阶段：高阶多因子引擎与截面分析 (WorldQuant 101 Alphas)

目标：突破单资产时序分析的局限，构建全市场横截面数据流，并整合工业级量化因子库，实现“传统多因子+大模型”的终极融合。

[ ] 6.1 全市场截面数据流 (Cross-Sectional Data Bus)：将数据总线从“单只股票的 Tick 推送”升级为“全市场多标的的截面 Bar 快照”，为截面排名提供数据基础。

[ ] 6.2 矩阵级因子计算引擎 (Matrix Factor Library)：基于 Numpy/Pandas 实现论文中的 rank(), delay(), correlation() 等跨资产、跨时序的高阶矩阵算子。

[ ] 6.3 101 Alphas 因子池整合 (WorldQuant 101 Integration)：将 Zura Kakushadze 论文《101 Formulaic Alphas》中的 101 个真实量化公式逐一硬编码为纯函数，结合基本面另类数据（市值、行业分类等）实现每日自动批量计算。

[ ] 6.4 因子降维与大模型融合 (Factor-AI Fusion)：由于 LLM 无法直接理解海量微弱 Alpha 数值的物理意义，需将 101 个因子的输出通过主成分分析（PCA）等降维技术，提炼出“大盘情绪”、“行业轮动强度”等具备明确金融语义的高维特征，输入给 AI 基金经理做最终决策。

-----------

"架构的本质是控制复杂度，而在量化交易中，最优雅的控制是让每一行代码只做它该做的事。" —— Quant Engine Design Philosophy