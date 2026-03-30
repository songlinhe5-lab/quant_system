# 🌌 Quant Empire (智能量化交易中台)

![Version](https://img.shields.io/badge/version-v5.0-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-green.svg)
![Architecture](https://img.shields.io/badge/architecture-Event%20Driven-orange.svg)
![AI](https://img.shields.io/badge/AI-Multi--Agent%20Swarm-purple.svg)

基于 Python 3.10+ 与 **微内核架构 (Microkernel Architecture)** 打造的工业级、全异步事件驱动量化交易框架。

Quant Empire 不仅处理极高频的量价数据，还深度集成大语言模型 (LLM)，构建了像真实华尔街交易团队一样的 **AI 仿生决策网络 (Agentic Swarm)**。它能阅读新闻、感知宏观气候、进行策略辩论并基于历史经验自我反思（RAG）。本框架秉持“极度解耦”与“核心防腐”的设计哲学，所有业务逻辑均作为独立沙盒插件，通过配置动态反射装配，实现热插拔与零侵入扩展。

---

## ✨ 核心特性 (Key Features)

* 🧠 **AI 仿生决策网络 (Agentic Swarm)**：由幕僚长 (Router)、特定领域专家 (Trend, Mean Reversion 等) 和主理人 (CIO) 构成的三层决策管线。支持大模型 (DeepSeek, Gemini 等) 原生接入。
* ⚡ **微内核与全异步事件总线 (Event-Driven Microkernel)**：系统内核与业务完全隔离，基于 `asyncio` 构建非阻塞事件分发中枢。毫秒级流转 Tick -> Signal -> Order -> Fill 的完整生命周期。
* 🌍 **宏观气候感知 (Macro Regime Engine)**：实时监控 VIX、SPY 等全局指标，自动判定牛熊状态，动态切换底层风控与策略敞口。
* 🛡️ **三道防线风控 (Risk Matrix)**：前置唤醒拦截 (防 Token 消耗)、意向信号拦截 (防逻辑幻觉) 和物理执行拦截 (防资金透支) 组成的三维立体防御。系统策略层仅拥有“建议权”，风控中心拥有“一票否决权”。
* 🗄️ **双轨情报与零延迟账本 (Dual-Track & Shadow State)**：量价 Tick 数据与突发新闻情报双轨并行。基于券商成交回环被动维持局部真理状态机（内存账本），业务层读写 O(1) 延迟。
* 🔌 **强类型与动态装配**：采用 Pydantic 实体模型拦截脏数据，杜绝动态语言类型异常；通过 `config.yaml` 一键切换回测引擎与实盘网关。

---

## 🏗️ 架构拓扑 (Architecture Topology)

系统严格遵循依赖倒置原则，核心禁区与业务沙盒物理隔离。

```mermaid
graph TD
    classDef core fill:#1E293B,stroke:#3B82F6,stroke-width:2px,color:#F8FAFC,rx:10,ry:10
    classDef plugin fill:#F8FAFC,stroke:#94A3B8,stroke-width:2px,stroke-dasharray: 5 5,color:#334155,rx:10,ry:10

    subgraph Core [🛡️ 内核层 - 绝对禁区]
        EB(((⚡ EventBus\n异步事件总线)))
        CTX[(🧮 SystemContext\n统一账本与时钟)]
    end

    subgraph Plugins [🧩 插件生态层 - 业务沙盒区]
        P[📡 Providers\n行情数据/新闻源]
        S[🧠 Strategies\n多智能体/量化大脑]
        R{🚨 Risk\n三维风控拦截器}
        B[🏦 Brokers\n券商实盘/模拟通道]
        PORT[📊 Portfolio\n零延迟内存账本]
    end

    %% 事件流转脉络
    P == 1. Tick/News ==> EB
    EB -. 派发 .-> S
    EB -. 盯市 .-> PORT
    
    S == 2. Signal ==> EB
    EB -. 审核 .-> R
    
    R == 3. 放行 Order ==> EB
    EB -. 执行 .-> B
    
    B == 4. 成交 Fill ==> EB
    EB -. 同步资金 .-> PORT

    class Core core
    class Plugins plugin
```

---

## 🚀 快速启动 (Quick Start)

### 1. 环境准备
推荐使用虚拟环境进行隔离部署。系统要求 Python 3.10 或更高版本。
```bash
# 创建并激活虚拟环境
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 安装核心依赖
pip install -r requirements.txt
```

### 2. 配置环境变量
复制环境模板并填入您的 API Keys（如 Futu, Finnhub, DeepSeek, Gemini 等）：
```bash
cp .env.example .env
```

### 3. 配置组装图纸
在项目根目录调整 `config.yaml`。您可以通过注释掉特定插件，实现功能的随时降级、热替换或一键切换回测/实盘。

### 4. 一键点火
主入口会挂载总线、唤醒各种 Provider 和风控引擎，进入无限监听状态：
```bash
export PYTHONPATH=$PYTHONPATH:.
python main.py --log-level INFO
```

### 5. 启动战术指挥中心 (Dashboard)
在新的终端窗口中运行，提供实时的资产 KPI、决策意识流和双语情报监控大屏：
```bash
streamlit run dashboard/app.py
```

---

## 📚 文档与架构全景 (Documentation)

为了应对庞大的系统复杂度，我们将核心原理和开发指南进行了严格的结构化分类。

**🌟 新手与全景必读：**
* 🗺️ [**系统全景解析 (System Overview)**](docs/SYSTEM_OVERVIEW.md) - **强烈建议首先阅读**，包含系统目标、模块职责、端到端数据流的全貌梳理，帮助您快速建立对代码架构的整体认知。

**📂 详细文档目录 (`docs/`)：**

* **1-tutorials/ (教程区: 新人上手)**
  * [部署与启动检查清单 (Pre-flight)](docs/1-tutorials/pre_flight.md)
* **2-how-to/ (实操指南: SOP)**
  * [数据接入标准操作程序 (SOP)](docs/2-how-to/SOP_DATA_ROUTING.md)
* **3-reference/ (查询字典)**
  * [数据库字典 (Database Schema)](docs/3-reference/database_schema_v2.md)
  * [账户数据结构 (Account Schema)](docs/3-reference/03_Risk_and_Portfolio/ACCOUNT_SCHEMA_DESIGN.md)
* **4-explanation/ (核心架构原理)**
  * 🏛️ **基础架构**: [架构愿景](docs/4-explanation/01_Core_Architecture/ARCHITECTURE_VISION.md) | [双轨制架构](docs/4-explanation/01_Core_Architecture/DUAL_TRACK_ARCHITECTURE.md) | [回测时钟](docs/4-explanation/01_Core_Architecture/ARCHITECTURE_BACKTEST_CLOCK.md) | [微内核系统架构](docs/4-explanation/01_Core_Architecture/SYSTEM_ARCHITECTURE.md)
  * 🤖 **AI 与多智能体**: [多智能体协同](docs/4-explanation/02_AI_Agent_Swarm/ARCHITECTURE_AGENTIC_SWARM.md) | [RAG 神经进化](docs/4-explanation/02_AI_Agent_Swarm/RAG_Trading_Architecture.md) | [宏观市场状态机](docs/4-explanation/01_Core_Architecture/宏观市场状态机架构设计.md)
  * 🛡️ **资金与风控**: [统一拦截矩阵](docs/4-explanation/03_Risk_and_Portfolio/risk_management_system.md) | [高级风控引擎](docs/4-explanation/03_Risk_and_Portfolio/ARCHITECTURE_ADVANCED_RISK_ENGINE.md) | [凯利注码控制](docs/4-explanation/03_Risk_and_Portfolio/design_kelly_sizing.md) | [账本对齐系统](docs/4-explanation/03_Risk_and_Portfolio/reconciliation_system.md)
  * 🔌 **数据与网关**: [流式特征计算引擎](docs/4-explanation/01_Core_Architecture/ARCHITECTURE_FEATURE_ENGINE.md) | [全域路由网关](docs/4-explanation/04_Data_And_Gateway/ARCHITECTURE_DATA_GATEWAY.md) | [流式数据并发架构](docs/4-explanation/04_Data_And_Gateway/MARKET_DATA_STREAMING_ARCH.md) | [AI原生数据库](docs/4-explanation/04_Data_And_Gateway/AI_NATIVE_DB_ARCH.md)

---

## 🗺️ 路线图与演进

* 📍 **Roadmap**: 查看项目各阶段规划 ➔ [docs/ROADMAP.md](docs/ROADMAP.md)
* 🔄 **Changelog**: 查看近期迭代与修复 ➔ [CHANGELOG.md](CHANGELOG.md)

## 🤝 贡献指南 (Contributing)
我们在项目设计中严格遵守 SOLID 原则与高度解耦的 EDA 架构。所有 AI 代理的 Prompt 修改、新数据源的接入或新指标的编写，均可通过新增插件热插拔完成。如果您需要 AI 结对编程，请参考 `.github/copilot-instructions.md` 与 `AI_CODER_INSTRUCTIONS`。

---
*Built with ❤️ for the Cyber Wall Street.*
