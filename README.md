# 🚀 AI-Native Quant Framework (智能量化交易中台)

基于 Python 3.10+ 与 微内核架构 (Microkernel Architecture) 打造的工业级、全异步事件驱动量化交易框架。

本框架秉持“极度解耦”与“核心防腐”的设计哲学。内核仅负责标准的总线调度与上下文管理，所有业务逻辑（包括数据源、风控、策略决策、订单执行）均作为独立沙盒插件，通过 config.yaml 动态反射装配，实现热插拔与零侵入扩展。

## ✨ 核心特性 (Core Features)

- **🔌 微内核与动态装配 (Plugin Registry)**：系统内核与业务代码物理隔离。通过 YAML 配置一键切换回测引擎（Mock）与实盘网关，无需修改一行底层代码。
- **⚡ 全异步事件总线 (Async EventBus)**：基于 asyncio 构建的非阻塞事件分发中枢。毫秒级流转 Tick -> Signal -> Order -> Fill 完整交易生命周期。
- **🛡️ 强类型防腐层 (Pydantic Models)**：采用鸭子类型接口（Ports）与 Pydantic 实体模型，拦截脏数据，杜绝动态语言在极高频交易中的类型异常。
- **🚦 独立风控防火墙 (Risk Gateway)**：策略层仅拥有“交易意图”的建议权，所有订单必须经过具有“一票否决权”的风控中心审查拦截。
- **🧠 AI 智能体原生支持 (LLM Ready)**：架构设计天然契合大语言模型（LLM）的思维链（CoT）。策略大脑可随时从传统的数理均线无缝切换为大语言模型 API 驱动的智能体。

## 🏗️ 架构拓扑 (Architecture Topology)

系统严格遵循依赖倒置原则，外部组件统一遵守 `src/core/ports.py` 中的接口法典。

```mermaid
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

在项目根目录调整 `config.yaml`。你可以通过注释掉特定插件，实现功能的随时降级或热替换。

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

## 📚 文档 (Documentation)

为保持 README 的简洁性与系统高内聚低耦合的理念，所有详细架构解析和路线图均拆解归档于 `docs/` 目录下：

- [🧠 核心架构解析与代码映射](docs/ARCHITECTURE.md)
- [🗺️ 项目演进路线图 (Roadmap)](docs/ROADMAP.md)
- [⚡ 市场数据流架构设计](docs/MARKET_DATA_STREAMING_ARCH.md)
- [🌐 美股高可用网关设计](docs/US_MARKET_GATEWAY_ARCH.md)
- [🧩 特征工程引擎架构](docs/ARCHITECTURE_FEATURE_ENGINE.md)
- [⏱️ 回测时钟架构解析](docs/ARCHITECTURE_BACKTEST_CLOCK.md)
- [📡 数据网关重构架构](docs/ARCHITECTURE_DATA_GATEWAY.md)

-----------

> "架构的本质是控制复杂度，而在量化交易中，最优雅的控制是让每一行代码只做它该做的事。"
> —— Quant Engine Design Philosophy
