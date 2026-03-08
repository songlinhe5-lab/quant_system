# 智能量化交易中台架构白皮书 (The Masterpiece vFinal)

## 1. 架构总览与核心哲学 (Architecture Overview & Philosophy)

本项目是一个专为云端无人值守环境设计的、支持多市场（美股/港股）的智能量化交易基建。系统旨在解决传统量化系统“实盘回测不一致”、“架构耦合易崩溃”以及“AI 大模型输出不可控”的三大行业痛点。

### 1.1 核心设计理念 (Core Design Philosophy)

1. **微内核与极简主义 (Microkernel Architecture)**
   * **设计原因**：随着策略和数据源的增加，系统极易变成难以维护的“大泥球”。
   * **落地方案**：系统分为“绝对禁区”的内核层（Core）和“即插即用”的插件层（Plugins）。内核只定义标准数据实体和接口契约，完全不包含任何业务逻辑。新增任何功能（换券商、加风控）均通过新增独立插件实现，严格遵循**开闭原则 (OCP)**。
2. **面向事件编程 (Event-Driven Architecture)**
   * **设计原因**：量化交易充满高并发的混合 I/O 场景（如 WebSocket 行情推送、大模型 HTTP 推理等待）。传统同步调用会导致主线程阻塞，错失交易良机。
   * **落地方案**：引入异步事件总线（EventBus），所有组件通过发布/订阅 `TickEvent`, `SignalEvent`, `OrderEvent` 进行无状态解耦通信。做到“Fire-and-Forget（发后即忘）”。
3. **敬畏真实市场 (Respect Reality & Backtest Parity)**
   * **设计原因**：实盘与回测表现的巨大落差（未来函数、摩擦成本估算错误）是量化破产的主要原因。
   * **落地方案**：通过依赖注入（DI），全局抹平环境差异。强制引入统一时间钟 (`IClock`) 隔离物理时间与虚拟时间；强制引入 `IFeeModel` 与 `ISlippageModel` 模拟真实的滑点与交收成本。
4. **AI 能力沙盒化 (AI Sandbox & Least Privilege)**
   * **设计原因**：大语言模型（LLM）具有强大的逻辑推理能力，但也伴随着致命的“幻觉”。赋予 AI 直接操作系统的权限无异于引火烧身。
   * **落地方案**：剥夺 AI Agent 的越权执行能力。AI 仅作为认知大脑，其一切感知和干预市场的动作，必须通过系统发放的受控工具箱（`ISkill` 接口）完成。

---

## 2. 系统内核层 (The Unbreakable Kernel)

内核是整个系统流转的法典，任何业务代码严禁侵入此层。

### 2.1 核心数据模型 (Models)

* **设计原则**：纯数据结构，无状态，全系统通信的唯一合法载体。
* **数据契约防腐层 (Anti-Corruption Layer)**：采用 `Pydantic` 强类型校验。外部数据源（如 OpenBB/Futu）在抛出数据进入 EventBus 前，必须经过 Schema 校验。若外部 API 字段漂移（如类型变更、缺失），数据将在进入系统核心前被直接丢弃并告警，防止脏数据引发策略计算的崩溃（TypeError）。

### 2.2 异步事件总线 (Event Bus)

* **设计机制**：基于 `asyncio` 的核心消息管道。
* **垃圾回收陷阱防御**：系统内部维护了 `_background_tasks` 强引用池，防止高耗时任务（如等待大模型响应的 Task）在后台运行一半被 Python 的垃圾回收机制（GC）意外杀掉。
* **单点崩溃隔离沙盒**：总线在派发事件时，包裹了顶层 `try-except`。即使某个旁路插件（如日志打印）抛出致命异常，也会被封锁在沙盒内，绝不波及主交易循环。

### 2.3 动态注册中心 (Plugin Registry & IoC)

* **设计机制**：控制反转（IoC）容器的轻量级实现。
* **生命周期管理**：系统启动时，通过反射机制读取 `config.yaml` 动态实例化插件。并负责统一调用插件的 `startup()` 与 `shutdown()` 钩子，确保网络长连接和数据库句柄的优雅释放。

---

## 3. 插件生态层 (The Plugin Ecosystem)

业务能力的具体实现区，遵循“隔离开发，互不渗透”的原则。

### 3.1 数据源适配器 (Providers & Local Cache)

* **防频控代理 (Cache Proxy)**：为避免策略重启时重复请求第三方 API（如 Finviz/YFinance）导致 IP 封禁，数据接入层内置了透明的本地 SQLite/Parquet 缓存预热机制。命中缓存直接返回，未命中则请求外部并落盘。

### 3.2 策略与 AI 大脑 (Strategies & AI Agents)

* **传统轨与 AI 轨并行**：传统基于数学公式的 `IStrategy` 和基于大模型的 `IAgent` 均输出标准化的 `SignalEvent`，对下游风控和执行层完全透明。

### 3.3 受控技能库 (AI Skills)

* **安全边界**：将查询基本面、提议生成信号等动作封装为 `ISkill`。技能内部通过严格的代码定义了 AI 的入参规范，即使 AI 幻觉乱传参数，也会在技能内部被拦截，无法穿透至真实交易引擎。

### 3.4 独立风控网关 (Pre-Trade Risk Management)

* **一票否决权**：无论信号是严谨的数学公式算出的，还是 AI 推理出的，转化为实盘订单前必须经过风控拦截网。系统内置多维度的风控拦截（如：单票头寸暴露上限、最大回撤阻断、仙股黑名单）。

---

## 4. 物理防御与运维容灾层 (Resilience & Ops)

面向真实 VPS 环境与金融级资金安全的终极防御网络。

### 4.1 崩溃恢复与系统自愈 (Self-Healing)

* **状态注水 (State Hydrator)**：防范 VPS 断电重启。程序启动时，首先从本地数据库将昨日的持仓 (`Portfolio`) 和未决订单 (`Pending Orders`) “注水”回内存上下文，防止系统“失忆”导致重复下单。
* **看门狗守护 (Watchdog)**：防范 FutuOpenD 网关静默断开或 WebSocket 假死。通过定时探活心跳和数据流监测，超时五分钟无数据立即触发重启逻辑与企业微信/Telegram告警。

### 4.2 极限物理防线 (Extreme Failsafes)

* **全局熔断器 (Kill Switch)**：防范极端闪崩或系统逻辑失控。最高优先级的旁路插件，监听回撤阈值或外部 Webhook。触发后向全系统广播 `EmergencyHaltEvent`，强制锁死交易通道并尝试撤销所有未成交订单。
* **日终自动化对账 (EOD Reconciliation)**：防范本地账本与券商真实账本脱节。每日闭市后，自动比对本地 SQLite 的成交记录与券商的真实交割单，发现持仓或资金不符，立即冻结次日交易资格，等待人工平账。

### 4.3 审计与磁盘维护 (Audit & Hygiene)

* **AI 血缘审计 (Data Lineage)**：AI 不能成为“黑匣子”。所有的决策必须留下痕迹，系统强制拦截并将发往大模型的原始 Prompt、上下文以及 JSON 返回值落盘，与最终的交易信号强绑定，确保策略盈亏百分之百可回溯。
* **磁盘清道夫 (Auto Cleaner)**：防范云端 VPS 磁盘爆满导致的数据库锁死。每周定期扫描并清理旧的系统日志、Futu 底层日志及无用的缓存切片。

---

## 5. 系统配置与拓扑装配 (Configuration & Assembly)

### 5.1 环境机密隔离 (`.env`)

严格贯彻密钥与代码分离原则。`.env` 严禁提交至代码仓库，承担着所有敏感权限的管理。

```env
# ==========================================
# Broker / Gateway (如 FutuOpenD)
# ==========================================
FUTU_HOST=127.0.0.1
FUTU_PORT=11111
FUTU_UNLOCK_PWD=your_encrypted_password_here

# ==========================================
# AI / LLM APIs (如 OpenRouter/Anthropic)
# ==========================================
OPENROUTER_API_KEY=sk-or-v1-xxx
```

### 5.2 YAML 拓扑装配 (config.yaml)

全系统的唯一指挥枢纽，通过配置化决定系统的运行形态，实现真正的“零代码修改切换环境”。

```YAML
system:
  mode: "live"               # dev / backtest / live
  timezone: "Asia/Shanghai"  # 强制对齐时区

active_plugins:
  # 通过注释开关即可热插拔组件，无需触碰内核代码
  # sys_watchdog: ["src.plugins.system.watchdog.SystemWatchdog"]
  # providers: ["src.plugins.providers.openbb_screener.OpenBBNasdaqScreener"]
  # risk_filters: ["src.plugins.risk.blacklist.BlacklistFilter"]
  # brokers: ["src.plugins.brokers.futu_gateway.FutuBroker"]
```

### 5.3 容器化发布 (Docker Orchestration)

生产环境强制使用 Docker 编排。通过 docker-compose.yml 将 Python 核心交易引擎、FutuOpenD 交易网关、Redis 内存库（如需）划分在独立的容器虚拟网络中。通过 restart: always 策略提供进程级的终极保活，彻底隔离宿主机操作系统层面的环境污染与依赖冲突。
