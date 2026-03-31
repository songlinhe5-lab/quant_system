# 🛤️ 量化交易系统“双轨制”架构指南 (Dual-Track Architecture)

在现代量化工程实践中，区分业余玩家与华尔街顶级对冲基金（如 Citadel、Renaissance Technologies）的核心分水岭，就在于系统架构的划分。

将投研（Research）与实盘执行（Execution）混合在一个系统或一台服务器上，是量化开发中最致命的反模式（Anti-Pattern）。本系统遵循严格物理隔离的“双轨制”架构，以下是该架构的底层哲学与实施规范。

## 一、 核心哲学：投研与实盘的本质区别

我们可以用**“兵工厂（投研）”与“前线狙击手（实盘）”**的关系，来定义这两个阶段的不同使命。

### 1. 投研阶段 (Research Lab)：数字炼金术士

核心目的：寻找必胜的数学规律（寻找 Alpha）并验证它。

主要任务：

挖掘因子：例如提出假设“苹果每次发布财报前三天波动率会放大”，并调取过去 10 年的数据进行验证。

历史回测（Backtesting）：将策略放入过去 5 年的分钟级数据中，计算最大回撤、胜率、夏普比率，证明其盈利能力。

参数寻优（Optimization）：通过千万次暴力计算，找出均线的最优天数、止损的最佳百分比。

特性：极其消耗算力、需要加载海量历史数据（几十 GB）、运行时间长、允许代码随时报错和反复修改 (草稿纸属性)。

### 2. 实盘阶段 (Execution Engine)：无情的印钞机

核心目的：在现在的时空中，用最快的速度精准开枪。

主要任务：

毫秒级监听实时行情流。

极速计算当前特征（只关注当下的滑动窗口）。

穿透风控防火墙，向交易所极速下发订单。

特性：极致轻量、纯异步非阻塞（Async）、高可用、零容错（标准件属性）。

## 二、 架构隔离：为什么绝对不能在同一个系统里？

如果试图用同一个 Python 进程或同一套代码框架（如把 OpenBB 直接嵌在实盘网关里）来解决所有问题，将引发致命灾难：

### 1. “挖掘机”与“F1赛车”的性能冲突 (Sync vs Async)

实盘引擎基于 asyncio 事件驱动，追求 50 毫秒内的极速响应。

投研环境经常执行诸如 pandas.groupby().mean() 的重度同步运算。

如果混合在一起，重度计算会瞬间**阻塞（Block）**整个事件循环。在系统卡死的几秒钟内，极佳的交易窗口将流失，甚至会导致错失撤单时机而造成爆仓（滑点 Slippage）。

### 2. 依赖灾难 (Dependency Hell)

投研环境需要安装 Pandas, Scikit-learn, TensorFlow, OpenBB 等数百个重型包，体积多达数 GB，且容易产生依赖冲突。

实盘服务器只需要极简的网络请求库（如 aiohttp, futu-api）。引入重型包会极大地增加实盘服务器内存泄漏（OOM）和崩溃的风险。

### 3. 代码安全与污染

投研代码是灵活多变的，而实盘代码必须是雷打不动的。隔离可以防止因为修改了一行数据分析的绘图代码，而意外导致实盘平仓逻辑失效。

## 三、 思想交汇：实盘需要从投研拿什么数据？

重要原则：实盘系统绝对不需要投研系统传给它任何“历史原始数据”！ 就像炒菜机器人不需要知道菜谱是怎么研发出来的，实盘系统只需要获取投研提炼出的**“智慧结晶”**。

这两条轨道不共享代码，仅通过以下三种数据进行逻辑交汇：

### 1. 交易规则 (Logic / AI Prompts)

投研得出结论：“当波动率处于历史低位且均线多头排列时，做多胜率极高”。这个结论被固化为一段核心代码或 AI 的 System Prompt 注入实盘系统。

### 2.最优参数 (Parameters)

投研验证出的具体数值，如 [3, 5] 周期均线、volume_surge > 1.5 的阈值。这些数字直接写在实盘系统的 config.yaml 中。

### 3. 标的池 (Universe / Watchlist)

投研筛选出该策略最适合的股票列表（如 AAPL, TSLA），并将其作为实盘系统的订阅目标。

## 四、 双轨制全景部署映射

为贯彻上述哲学，本系统的物理部署严格分为两轨：

```mermaid
graph TD
    subgraph "🟢 轨道一：投研实验室 (本地/算力服务器)"
        A1[Jupyter Notebook]
        A2[OpenBB]
        A3[Pandas / Scikit-learn]
        A4[海量历史数据]
        A1 -- 使用 --> A2;
        A1 -- 使用 --> A3;
        A2 -- 拉取 --> A4;
    end

    subgraph "🔴 轨道二：实盘执行引擎 (云端VPS)"
        B1[Quant Empire 主程序]
        B2[EventBus]
        B3[轻量级Gateway]
        B4[实时行情API]
        B1 -- 包含 --> B2;
        B1 -- 包含 --> B3;
        B3 -- 连接 --> B4;
    end

    subgraph "💡 智慧结晶 (单向流动)"
        C1{交易规则 / AI Prompts}
        C2{最优参数}
        C3{标的池}
    end

    A1 -- 提炼 --> C1;
    A1 -- 提炼 --> C2;
    A1 -- 提炼 --> C3;

    C1 -- 注入 --> B1;
    C2 -- 注入 --> B1;
    C3 -- 注入 --> B1;

    classDef research fill:#E2F5EA,stroke:#34A853,color:#333;
    classDef execution fill:#FCE8E6,stroke:#EA4335,color:#333;
    classDef wisdom fill:#E8F0FE,stroke:#4285F4,color:#333;

    class A1,A2,A3,A4 research;
    class B1,B2,B3,B4 execution;
    class C1,C2,C3 wisdom;
```

### 🟢 轨道一：投研实验室 (本地环境)

部署位置：开发者的本地电脑（Mac/Windows）或独立算力服务器。

技术栈：Python 3.11 + OpenBB + Jupyter Notebook + Pandas。

工作流：在隔离的 Conda 环境中启动 Jupyter，调用 OpenBB 获取海量数据进行因子挖掘和策略回测。

### 🔴 轨道二：实盘执行引擎 (云端 VPS)

部署位置：云端 Linux VPS（如 Ubuntu）。

技术栈：EventBus + Microkernel + aiohttp + Futu-API。

工作流：使用极简的 requirements.txt。抛弃沉重框架，使用原生异步代码（如 USMarketGatewayProvider）直连轻量级外部 API (Finnhub/iTick)，驱动极速交易。

## 五、 落地实施步骤

### 1. 净化实盘执行端 (VPS)

彻底剔除不需要的投研包（删除 OpenBB 及重型科学计算库）。

维持 requirements.txt 的极简状态（仅保留 pydantic, aiohttp, futu-api 等核心通信与网络库）。

敏感参数（API Keys）必须抽离至 .env 文件。

### 2. 搭建投研开发端 (Local PC)

在本地安装 Miniconda。

创建专属研究环境：
```bash
conda create -n quant_research python=3.11
```

安装投研全家桶：
```bash
pip install openbb jupyter pandas
```

### 3. 日常迭代闭环

在本地 Jupyter 中利用 OpenBB 跑通新策略的回测。

将验证成功的规则、参数、标的提取出来。

更新至 VPS 的 config.yaml 和策略插件中，完成实盘迭代。
