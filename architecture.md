# 智能量化交易中台架构大纲 (The Ultimate Edition)

## 1. 架构核心哲学 (Core Philosophy)
本项目采用 **微内核与插件化架构 (Microkernel & Plugin Architecture)**，专为云端无人值守环境设计，完美融合传统数理策略与 AI Agent 大脑。

1. **一切皆插件 (Everything is a Plugin)**：内核代码 (`src/core/`) 绝对零业务。所有的外部数据源、风控、策略和 AI 工具均以外挂插件形式装配，遵循开闭原则 (OCP)。
2. **异步事件驱动 (Async Event-Driven)**：组件间通过内存的 `EventBus` 传递标准化数据实体，彻底解耦。遵循“发后即忘 (Fire-and-Forget)”原则。
3. **AI 能力沙盒化 (AI Sandbox)**：AI (LLM) 仅作为认知决策大脑，剥夺其越权执行能力。动作必须通过受控的 `ISkill` 工具箱执行，且所有输出必须经由风控网关拦截。
4. **防御性与自愈 (Resilience & Self-Healing)**：内置防腐层 (Pydantic)、状态注水 (防断电)、全局熔断 (Kill Switch) 与网络长连接池生命周期管理，敬畏真实金融市场的极端摩擦。

---

## 2. 目录结构与模块定义 (Directory Structure)

```text
nasdaq_quant_project/
├── architecture.md               # 架构宪法与 AI 开发指令 (本文件)
├── .env                          # 本地机密保险箱 (严禁提交 Git)
├── config.yaml                   # [系统总控] 决定加载哪些插件与环境拓扑
├── requirements.txt              # 核心依赖清单 (aiohttp, pydantic, pyyaml等)
├── src/
│   ├── core/                     # 【内核禁区】绝对稳定，严禁混入业务逻辑
│   │   ├── models.py             # 标准实体 (基于 @dataclass(kw_only=True) 与 Pydantic)
│   │   ├── ports.py              # 全局契约 (IProvider, IStrategy, IAgent, ISkill, IRisk, IBroker)
│   │   ├── context.py            # 全局上下文 (注入时钟 IClock 和记账簿 IPortfolio)
│   │   ├── event_bus.py          # 异步发布-订阅总线 (防 GC 回收机制与沙盒隔离)
│   │   └── registry.py           # IoC 容器，读取配置动态实例化插件，管理生命周期
│   │
│   └── plugins/                  # 【插件沙盒区】即插即用，绝对隔离，禁止跨目录 Import
│       ├── system/               # 底层运维：看门狗(watchdog)、状态唤醒(hydrator)、全局熔断(kill_switch)
│       ├── time_clocks/          # 统一时间戳：真实物理时间 / 回测虚拟时间
│       ├── providers/            # 数据源接入：Yahoo Finance, OpenBB, 富途高频快照
│       ├── strategies/           # 传统策略轨：多因子、均值回归等数理逻辑
│       ├── ai_agents/            # AI 决策轨：Claude/GPT 等大模型解析引擎
│       ├── ai_skills/            # AI 工具箱：受控原子能力 (如 DraftSignalSkill)
│       ├── risk/                 # 风控拦截网：黑名单、仓位暴露阻断 (拥有最终一票否决权)
│       ├── portfolio/            # 记账本：同步券商真实购买力 / 纯内存虚拟记账
│       ├── brokers/              # 订单执行网关：FutuOpenD 实盘路由 / 回测撮合引擎
│       └── observers/            # 旁路审计：TG 告警、日终自动化对账、AI Prompt 血缘留痕
│
└── main.py                       # 系统启动入口 (组装 Core -> 挂载 Plugins -> 启动 EventBus)
```

## 3. 核心流转机制 (Core Flow)
系统没有任何组件会主动调用另一个组件的业务方法，全部通过 EventBus 流转标准实体：

Providers 拉取外部数据 -> 经过 Pydantic 清洗 -> 发布 TickEvent。

Strategies / AI Agents 监听 TickEvent -> 计算或大模型推理 -> 发布 SignalEvent。

Risk 监听 SignalEvent -> 检查安全边际与系统熔断状态 -> 放行则转化为 OrderEvent。

Brokers 监听 OrderEvent -> 异步调用券商 API 执行 -> 返回 FillEvent。

## 4. 给 AI 的开发 SOP (终极戒律 / AI Coder Instructions)
⚠️ TO AI ASSISTANT: > 当人类开发者要求你“写一个新功能或新插件”时，你必须将以下规则视为最高优先级。违反任何一条禁令，你的代码将被直接拒绝。

### ⚡ 四大绝对禁令 (CRITICAL BANS)
[禁令 1：不可变内核] 绝对禁止修改 src/core/ 目录下的任何已有契约或数据结构。需要新功能，请基于 ports.py 中现有的接口去实现外部插件。

[禁令 2：零跨域依赖] 绝对禁止在 src/plugins/ 下的一个子目录去 import 另一个子目录。组件间通信的唯一合法途径是发布/订阅 src.core.models 中的事件。

[禁令 3：私有状态幻觉] 绝对禁止在插件内私自维护“当前时间”或“持仓资金”。获取时间必须调用 context.clock.now()；获取资金必须调用 context.portfolio.get_position()。

[禁令 4：同步阻塞致命伤] 系统基于 asyncio。网络 I/O 必须使用异步库（如 aiohttp）。绝对禁止使用 requests 或 time.sleep 等阻塞主事件循环的代码。

### 🛠️ 插件开发六步标准流程 (SOP)
·Step 1: 认领鸭子类型契约。插件类必须隐式或显式实现 ports.py 中的某一 Protocol。

·Step 2: 强类型数据防腐。接入外部 API 或 LLM JSON 时，必须定义 Pydantic BaseModel 进行第一层数据清洗与参数校验，捕获 ValidationError，绝不向内核直接投递脏字典。

·Step 3: 生命周期连接池复用。如果插件用到网络请求或数据库连接，必须在无参的 async def startup(self): 中初始化 aiohttp.ClientSession 等资源，并在 async def shutdown(self): 中优雅释放。禁止在函数内部频繁创建/销毁连接器。

·Step 4: 物理熔断强制检查。在执行外部拉取、草拟信号、发单等高危动作的第一行，必须显式检查：if self.context.is_halted(): return。

·Step 5: 防御性编程。所有的外部 API 请求必须带有 timeout 参数和 try-except 块。异常应通过 logger.error(exc_info=True) 记录并返回安全默认值（如 None 或 []），绝不能抛出异常导致进程崩溃。

·Step 6: AI Skill 特例要求。如果你在开发 ISkill，必须提供详尽的 @property def description(self) -> str:，清晰告知 LLM 该工具的参数边界与使用时机。

图 1：系统微内核静态拓扑图 (Static Topology)
这段代码展示了内核与外围插件是如何彻底隔离的。
https://mermaid.live/edit#pako:eNqNV-tPGlkU_1duxjQZEzQwPASSbQKCSdPtStQPzdZNM8qoRAQzDF2tMcF3fVRB6_tJ64NuK1ofK4Lo_7LLvTN8av-EPTPDY8S1ej-QmTn3nPO7v_O4hwGqPejlKDvVybO9XajF1RpAsJ48Qb9ULkR2LvDVHD5cxmMpRDcL_X4OuXztgi8YYPn-6rsaJVt4fIzspPBM-vvVGrn4lh8e-TcylEvtSccJ5eE9njvKXZ-LU0eIBrm0sInTi9LkSbVqod3PhkIurgO1B3nu9dtggEMdPr_fXmVwMzajUxcS-GA3Z68yOq1Mg6XwWvOnzyt02ZnePl170B_k7VUN1gZHQ72O77Mb9Dq-H35LAMncfC7ztwoQX0XIh2vARU5WxfV5PLMEoM7HAI60uiamb6TrSxIfr4TW6w93-gJacAV3RXA2kwPw3QVX-OBlQ10sz7P9dmRG5iJko9FkMJtvQy6DBkpvRsTMKECXiY1kAB2d_7KSSyfJ1kcxna1W2J3KpabJ0gQtnn2BQ6inkiV4Lyam93OpWZKI461pmuxM4IlxIL_ybF3htuKZzDa3vky4y1ZXp68g3KQhXFkyekZBz-jvxDMgcH1CwbjVaa4vhc9eZXExVpft_mgqq8JgSGADXpb3FizeSgh7FWO2GN3OBy2WCM6l1vBUXM0NMjOJp7alkSzZXgAWge9yHBaPyfskSUdpMXNTyZ2XFdjXAaixYsrqnTaroQRJb7ZZLI87JHgSD5fExT2ImOMZ3j2QRmN0fnO-0mMbz0IialzqLU6Ly1R2abUZnMxjXeY_zZLZAzEbw2OntJj-WOmN94W6tc7cDSZY5QypZyyM5bHO8LsUXhwnkwdSfIYmn1crnXF9XLvWWYOtzmgox9ftMFv19Y92loxLyTiOzuLpXVocOq50xoa9PkHrzWKqM1nLyW-qM5sfEbqfNFRpalgcvsTJtdzlJKJ_A0-he7toKNymtuh66IHo1Y_t9fj31BwSTzNiZrvQX78Nq9IaJGY28dGluD8ELe0P1YC83E6apv9ZiyP3Gy4gOMOh1tYAvhomh3u59LSc5EoLqa6uLqvUt7x8Rf_YPkii5v6QwPXUqyULiuA3l4qQ5b_zy2eQklLyWDrbJxtfqzUOPY1NLc0AdmEDeYK8IPvLpw7xYVT8loGWQ2b38NwncroIN4pG60Wjy_2roraPXgArfgXndjqXnvX0e9mA4GsX10bVdoWTW7nsQkGZC3iLhJf48iiNOSRTdvC50OjFD9sE-h_wVZTWFIu90PO1rHlkJHHk4YNvfF6OV8DsLuVHEqXCV8tDoyKDP9hBzQLPClynj5N1clc7QBnoiNHxfCQjXcfUctaoOUBtdwk5niFHJwRI9XSgtmcymwBFtey1np7LubAj5wKoNXdDpt5Sw3PLUL94KpHLbpDJaY1m08CP7bUEaoIClhXGLsjGJARU3Evg6D4ePyWbI8CyWv-DZTUn-JvbR04561UulKKFOIjrcPPskpWFfGQtP7SgcdUIOrEhGWNjW4jj36iKZHlIujhSy1BOoHhEvFqRbrJS6q-78fz_ArrZgnwF3dz1pnQO97Tb2_mTGgIbhlqU31yF4Ksa-ZUTaSyKaPVm_341o-aHKsSReTGbJDMTOBorVJhyYxaqw4NqwNjQOU6-Q7U1T9VcV0XN94sc94ua7hc57xcpj7IYBgEcVcVqAWmoY2oRpIB8bLXOz4ek7FdE46kd8WRZDp1yeDyWwMkJnFzF62diZrHUJUoHBsqBQDK1jifSqMXX3q3sgM9PobUUjw6bmNKmZl9ngPXf3VYiowZJxyPihwS-2IMUhPenkNIFU88ftqXudCv8kLNrPBcrbFN4aCoSC3aMQEH0nXQwCsMdXC-okYdaftCYskux5SxGAmyZSpgaoN4eNCJvwtEZaLPS-Wh-IqbYg8Z6z1YpmoVSwocrJP5J2dr40yIQMzG4QtThHNGO3l5_P1KG8_sLQbnj1LuiNFJrJcWuqBlqixDUDYAZhsJbxlpeFse5W5bk7NSp-Viazm7b8pRnJO3nZp1DBxlQnma0wqby3KH97CxPCNrPjZq7nNLBXx2fl7ILfJjTUT0c38PKr9SArNFKCV1cD9dK2eHRy3WwYb_QSrUGBkGtlw38Hgz2FDX5YLizi7J3sP4QvIV74RCcy8fCpdNT-spDA-P4-mA4IFB2g9WqGKHsA1QfvBqttQzD6PVGK_yJsdj0jI7qp-xmW63RwJgMdXU2g8lkZEyDOuqt4lZfa60z6zXLMPgfAMGUdQ

```
graph TD
    %% ================= 样式字典 (Style Dictionary) =================
    %% 内核区：深邃、严谨、不可侵犯 (深蓝底色)
    classDef core_zone fill:#1E293B,stroke:#3B82F6,stroke-width:2px,color:#F8FAFC,rx:10,ry:10
    %% 插件区：开放、沙盒化 (浅色虚线边框)
    classDef plugin_zone fill:#F8FAFC,stroke:#94A3B8,stroke-width:2px,stroke-dasharray: 5 5,color:#334155,rx:10,ry:10

    %% 核心组件：总线(高亮枢纽)、上下文(紫色沙盒)、契约与模型(标准蓝)
    classDef hub fill:#F59E0B,stroke:#D97706,stroke-width:4px,color:#FFFFFF,rx:20,ry:20
    classDef context fill:#8B5CF6,stroke:#6D28D9,stroke-width:2px,color:#FFFFFF
    classDef standard fill:#3B82F6,stroke:#2563EB,stroke-width:2px,color:#FFFFFF

    %% 业务插件按功能染色：
    %% 数据源(绿)
    classDef data_node fill:#10B981,stroke:#059669,stroke-width:2px,color:#FFFFFF
    %% 策略与AI大脑(青)
    classDef brain_node fill:#06B6D4,stroke:#0891B2,stroke-width:2px,color:#FFFFFF
    %% 风控网关(红)
    classDef risk_node fill:#EF4444,stroke:#DC2626,stroke-width:2px,color:#FFFFFF
    %% 券商执行(橙)
    classDef exec_node fill:#F97316,stroke:#EA580C,stroke-width:2px,color:#FFFFFF
    %% 审计后勤(灰)
    classDef audit_node fill:#64748B,stroke:#475569,stroke-width:2px,color:#FFFFFF

    %% ================= 节点定义 (Nodes) =================
    subgraph Core [🛡️ 系统内核层 Core - 绝对禁区]
        EB(((⚡ EventBus\n异步事件总线)))
        CTX[(🧮 SystemContext\n统一时间与记账本)]
        PORTS[📜 Ports\n鸭子类型接口法典]
        MODELS[📦 Models\n基于Pydantic的标准实体]
    end

    subgraph Plugins [🧩 插件生态层 Plugins - 业务沙盒区]
        P[📡 Providers\n外部数据源网关]
        S[🧠 Strategies\n传统数理逻辑策略]
        A[🤖 AI Agents\n大模型推理大脑]
        SK[🛠️ AI Skills\n大模型受控动作手]
        R{🚨 Risk\n具有一票否决权的风控}
        B[🏦 Brokers\n券商实盘交易通道]
        O[👁️ Observers\n旁路审计与血缘追踪]
    end

    %% ================= 连线与依赖 (Edges) =================
    %% 1. 静态依赖防腐 (虚线，插件依赖倒置指向内核契约)
    P -. 遵守 .-> PORTS
    S -. 遵守 .-> PORTS
    A -. 遵守 .-> PORTS
    R -. 遵守 .-> PORTS
    B -. 遵守 .-> PORTS
    PORTS -. 组合 .-> MODELS

    %% 2. 动态事件流转 (加粗实线，全宇宙围绕 EventBus)
    P == 1. 抛出 TickEvent ==> EB
    S == 2. 抛出 SignalEvent ==> EB
    
    A -- 调用工具 --> SK
    SK == 2. 抛出 SignalEvent ==> EB

    EB -. 派发 Signal .-> R
    R == 3. 合规放行 OrderEvent ==> EB

    EB -. 派发 Order .-> B
    B == 4. 抛出 FillEvent ==> EB

    EB -. 派发 Fill同步资金 .-> CTX
    EB -. 派发 Fill落盘存档 .-> O

    %% ================= 绑定样式 (Apply Styles) =================
    class Core core_zone
    class Plugins plugin_zone

    class EB hub
    class CTX context
    class PORTS,MODELS standard

    class P data_node
    class S,A,SK brain_node
    class R risk_node
    class B exec_node
    class O audit_node
```

图 2：事件生命周期动态流转图 (Event Flow)
这段代码展示了一笔交易从“感知行情”到“风控拦截”再到“最终成交”的严密生命周期。
https://mermaid.live/edit#pako:eNptVF1PE0EU_SuTeapJxdJWoRtDQqEkJCgETTSmLysd6oZ2t053CUpIioUWlH4JtAqGQhEkRiqJVQuL9MfYmd0-6U9w9oNaPuZhsjN7zr3n3jMzs3BCCiHIwTh6riBxAg0KfBjz0aAI2OAVWRKV6FOErXWMx7IwIcR4UQZjgI-DMSxNCyGEgYPsv2ptLurvs3T9iGaqN64SAn6DEZhGouxX4oyRWqTbdZpQtZPGNfD-YQP-QMa8jMIvwC1joz_MyFeh4wZyXIhPAUdrN0uzn2jubVP9cU1QU4IfS1Om5KU6WU-1Ehut-dVrsAMPH5slSlielCKCBBx69Uiv7dMPXxjawo_d7OsL-DlAcgVST4KHwsSUWSBw0O00Saf0nRWaXLSDB_wM3T_MAVo7Y4T_aOu3Nd-XZASkaabPQGpqTm-kWUvJ4b5e3dGqJbpUBCMj9wDNHmj51N2n-Fafg-QLYEASZTQjA61WIbkiLf1olWrNepauzDfV8-r6hy_KfSCERT5iC24eH5FMkS7kyObZjU5FpuzxtuoO0mXFDPS3vHEAmK2kkaRv9unSZ-1X4c_phqmT7iZoea-lFkg-QzLrvxPz2jdVU8taao0WD9lS_77QShfIx3KznmFzpwg-IgPLW_aPWca6wnpsZrDFGmP8pl1gs14hp8lmY4fkfv45XaHLqyR9Ah7xWBTEMKClPdIoWTQUiSM7cjvs2hnz7ULYC20bxezE213TPpRJdUuvVlhBNgOJoSvt87fb9598uXt-w-4FfXeRvt6jxTSTbeQ7S4AhRVZGY0gcZJegefKRvluly4nOFP6L-oaEyLmppM6O67IlkqoF7dUxecu68UZTD_XasbaxQJfyLCTZ3GJJr7rOrkBbeDvqZd0WaHmXpHMk91VbO7BsNPRXtsjrbTu7eRChE4axEIKcjBXkhFGEo7yxhLNG1CCUn6EoCkKOfYbQJK9E5CAMinOMxq7kE0mKnjOxpISfQW6SZ_Y5oRILsVfCfrrau5g5gfCApIgy5Lo9ZgzIzcIZY9Xb5Xa7XS5Pr9vnueNzuZ3wBeRu-7o83W5vd0-Pr9vr9bi9c0740szq6urt8fo6x9w_sxlBlA

```
sequenceDiagram
    autonumber
    participant P as Provider (如雅虎数据)
    participant EB as EventBus (内核总线)
    participant AI as Strategy / AI Agent
    participant R as Risk (风控插件)
    participant B as Broker (券商通道)
    participant CTX as Portfolio (记账本)

    P->>EB: 发布 TickEvent (标准行情)
    EB->>AI: 派发 TickEvent
    
    Note over AI: 经过数学计算或 LLM 推理<br/>(向 Context 索取时间与持仓)
    AI->>EB: 发布 SignalEvent (买卖意图)
    
    EB->>R: 派发 SignalEvent
    Note over R: 🚨 核心拦截网：<br/>检查黑名单、系统熔断、资金够不够
    
    alt 风控不通过 (拦截)
        R-->>EB: 丢弃信号，打出 Warning 日志
    else 风控通过 (放行)
        R->>EB: 发布 OrderEvent (真实订单)
    end
    
    EB->>B: 派发 OrderEvent
    Note over B: 组装报文，发往 FutuOpenD / 交易所
    
    B->>EB: 发布 FillEvent (带有真实滑点和手续费的成交回报)
    
    EB->>CTX: 派发 FillEvent
    Note over CTX: 扣减可用资金，增加真实持仓
```