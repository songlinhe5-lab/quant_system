# 🌌 Quant Empire (赛博华尔街)

![Version](https://img.shields.io/badge/version-v5.0-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-green.svg)
![Architecture](https://img.shields.io/badge/architecture-Event%20Driven-orange.svg)
![AI](https://img.shields.io/badge/AI-Multi--Agent%20Swarm-purple.svg)

Quant Empire 是一个基于 **事件驱动架构 (EDA)**、**微内核设计 (Microkernel)** 以及 **大模型多智能体 (LLM Multi-Agent Swarm)** 的次世代量化交易引擎。它不仅处理毫秒级的量价数据，还能像真实的华尔街交易团队一样，阅读新闻、感知宏观气候、进行策略辩论并自我反思。

---

## ✨ 核心特性 (Key Features)

* 🧠 **AI 仿生决策网络 (Agentic Swarm)**：由幕僚长 (Router)、特定领域专家 (Trend, Mean Reversion, Black Swan 等) 和主理人 (CIO) 构成的三层决策管线。
* 🌍 **宏观气候感知 (Macro Regime Engine)**：实时监控 VIX、SPY 等全局指标，自动判定牛熊状态，动态切换底层风控与策略敞口。
* ⚡ **事件驱动架构 (Event-Driven)**：抛弃数据库轮询。从 Tick 接收、特征计算、AI 决策到订单执行，全部通过高速内存事件总线无锁流转。
* 🛡️ **三道防线风控 (Risk Matrix)**：前置唤醒拦截 (防 Token 消耗)、意向信号拦截 (防逻辑幻觉) 和 物理执行拦截 (防资金透支) 组成的三维立体防御。
* 🗄️ **双轨情报流 (Dual-Track Data)**：量价 Tick 数据与突发新闻情报 (News) 双轨并行，支持 Gemini/DeepSeek 极速神经汉化并投喂给 AI。
* 💼 **零延迟内存账本 (Shadow State)**：基于券商成交回环被动维持的局部真理状态机，业务层读写 O(1) 延迟。

---

## 🚀 快速开始 (Getting Started)

### 1. 环境准备
项目要求 `Python 3.10+`。建议使用虚拟环境：
```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 配置环境变量
复制环境模板并填入您的 API Keys（如 Futu, Finnhub, DeepSeek, Gemini 等）：
```bash
cp .env.example .env
```

### 3. 系统配置
检查根目录下的 `config.yaml`，按需配置您想要订阅的标的 (`watch_list`)、宏观系统以及使用的券商通道。

### 4. 启动核心引擎
主入口会挂载总线、唤醒各种 Provider 和风控引擎，进入无限监听状态：
```bash
python main.py --log-level INFO
```

### 5. 启动战术指挥中心 (Dashboard)
在新的终端窗口中运行，提供实时的资产 KPI、决策意识流和双语情报监控大屏：
```bash
streamlit run dashboard/app.py
```

---

## 📚 核心文档导航 (Documentation Index)

为了应对庞大的系统复杂度，我们对文档进行了严格的结构化分类。点击下方链接深入了解各个子系统：

### 🏛️ 架构设计哲学 (Global Architecture)
* 📖 [架构演进白皮书 (Architecture Whitepaper)](docs/Core_Architecture/ARCHITECTURE_WHITE_PAPER.md) - 核心必读：事件溯源与本地影子状态机的设计理念。
* 🔄 [双轨驱动架构设计 (Dual Track)](docs/Core_Architecture/DUAL_TRACK_ARCHITECTURE.md) - 行情与非结构化文本的融合方案。
* 🧩 [微内核组件契约 (Core Architecture)](docs/Core_Architecture/ARCHITECTURE.md) - 系统接口、端口与总线流转规范。

### 🤖 AI 与多智能体网络 (AI & Swarm)
* 🧠 [多智能体协同架构 (Agentic Swarm)](docs/Core_Architecture/ARCHITECTURE_AGENTIC_SWARM.md) - 幕僚长与专家内阁的辩论及提权机制。
* 🌍 [宏观市场状态机 (Macro Regime Engine)](docs/Core_Architecture/宏观市场状态机架构设计.md) - V5.0 核心：感知宏观水温与自适应切换。
* 💭 [RAG 交易反思系统 (Trading Reflection)](docs/Analytics_And_Notification/RAG_Trading_Architecture.md) - AI 的“海马体”：基于历史胜率的自我修正。

### ⚙️ 核心交易引擎 (Core Engines)
* 📈 [流式特征计算引擎 (Feature Engine)](docs/Core_Engines/ARCHITECTURE_FEATURE_ENGINE.md) - 将乱序 Tick 秒级合并计算 MA/MACD/RSI 的 O(1) 算法。
* ⏳ [回测时钟沙漏 (Backtest Clock)](docs/Core_Engines/ARCHITECTURE_BACKTEST_CLOCK.md) - 打通实盘与回测时间轴的“时间主宰”机制。
* 🗄️ [AI 原生数据库设计 (AI Native DB)](docs/Core_Engines/AI_NATIVE_DB_ARCH.md) - 混合向量检索的数据 Schema。

### 🛡️ 资金与风控矩阵 (Risk & Portfolio)
* 🚦 [统一拦截矩阵 (Risk Management)](docs/design/risk_management_system.md) - 从前置唤醒到物理执行的三道防线设计。
* 🧮 [凯利注码分配引擎 (Kelly Sizing)](docs/design_kelly_sizing.md) - 结合胜率与宏观水温的动态头寸缩放。
* ⚖️ [账本对齐系统 (Reconciliation)](docs/design/reconciliation_system.md) - 内存账本与券商底层（如 Futu）绝对真理的无缝对齐。

### 🔌 数据与路由网关 (Data Gateway)
* 🔀 [全域市场路由网关 (Gateway Blueprint)](docs/Data_And_Gateway/ARCHITECTURE_DATA_GATEWAY.md) - 主备容灾、抢占路由及异构数据源管理。
* 🌊 [流式数据与并发架构 (Streaming Arch)](docs/Data_And_Gateway/MARKET_DATA_STREAMING_ARCH.md) - WebSockets 与 REST 轮询的双保险设计。
* 📝 [数据接入标准操作程序 (SOP)](docs/Data_And_Gateway/SOP_DATA_ROUTING.md) - 接入新数据源（如 YFinance, Finnhub, AKShare）的规范。

---

## 🗺️ 路线图与更新日志

* 📍 **Roadmap**: 查看项目各阶段规划 ➔ [ROADMAP.md](docs/Planning_And_Roadmap/ROADMAP.md)
* 🔄 **Changelog**: 查看近期迭代与修复 ➔ [CHANGELOG.md](CHANGELOG.md)

## 🤝 贡献指南 (Contributing)
我们在项目设计中严格遵守 SOLID 原则与高度解耦的 EDA 架构。所有 AI 代理的 Prompt 修改、新数据源的接入或新指标的编写，均可通过新增插件热插拔完成。如果您需要 AI 结对编程，请参考 `.github/copilot-instructions.md` 与 `AI_CODER_INSTRUCTIONS`。

---
*Built with ❤️ for the Cyber Wall Street.*


docs/
├── README.md                           # 【主页】导航入口
├── ROADMAP.md                          # 项目规划
└── Backlog.mp                          # 需求池（这类项目管理文件放在根目录即可）

├── 1-tutorials/                        # 【教程区：新人上手】
│   ├── pre_flight.md                   # 部署与启动前的检查清单
│   └── 05_Development_Guide/           # 你原有的 05 文件夹整体移入（本地环境配置等）
│
├── 2-how-to/                           # 【实操区：SOP 与操作指南】
│   └── SOP_DATA_ROUTING.md             # 你的数据路由标准操作手册
│   # (未来这里会补充：how-to-add-agent.md, how-to-deploy.md 等)
│
├── 3-reference/                        # 【字典区：查询手册】
│   ├── database_schema_v2.md           # 数据库结构字典
│   └── 03_Risk_and_Portfolio/
│       └── ACCOUNT_SCHEMA_DESIGN.md    # 账户数据结构定义
│
├── 4-explanation/                      # 【原理区：为什么这么设计】(你的主力军！)
│   ├── 01_Core_Architecture/
│   │   ├── ARCHITECTURE_VISION.md
│   │   ├── SYSTEM_ARCHITECTURE.md
│   │   ├── DESIGN_PATTERNS.md
│   │   ├── DUAL_TRACK_ARCHITECTURE.md  # 双轨制架构
│   │   ├── SYSTEM_TELEMETRY_DESIGN.md
│   │   ├── ARCHITECTURE_BACKTEST_CLOCK.md
│   │   └── 宏观市场状态机架构设计.md
│   │
│   ├── 02_AI_Agent_Swarm/
│   │   ├── ARCHITECTURE_AGENTIC_SWARM.md
│   │   ├── Agentic_Workflow.md
│   │   ├── RAG_Trading_Architecture.md # RAG 神经进化原理
│   │   └── AI原子工具箱架构设计.md
│   │
│   ├── 03_Risk_and_Portfolio/
│   │   ├── ARCHITECTURE_ADVANCED_RISK_ENGINE.md
│   │   ├── risk_management_system.md
│   │   ├── design_kelly_sizing.md      # 凯利公式仓位控制原理
│   │   ├── PERFORMANCE_TRACKER.md
│   │   └── reconciliation_system.md    # 对账系统原理
│   │
│   └── 04_Data_And_Gateway/
│       ├── ARCHITECTURE_DATA_GATEWAY.md
│       ├── AI_NATIVE_DB_ARCH.md
│       ├── MARKET_DATA_STRATEGY.md
│       ├── MARKET_DATA_STREAMING_ARCH.md
│       ├── US_MARKET_GATEWAY_ARCH.md
│       ├── NOTIFICATION_GATEWAY.md
│       └── DASHBOARD_DESIGN.md
│
└── adrs/                               # 【决策与病历本区：需求来源溯源】
    ├── PROVIDER_REFACTOR_BLUEPRINT.md  # Provider 重构蓝图（历史决策）
    ├── Phase4_Risk_and_RAG_Evolution.md# 第四阶段演进记录
    └── Phase5_Cross_Market_Arbitrage_and_RAG.md # 第五阶段演进记录