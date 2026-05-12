🗺️ 演进路线图 (Quant Empire Roadmap)

【系统提示】系统基础骨架已 100% 固化并成功登月，未来将全面向“跨市场路由”、“AI 原生智能”与“全自动资管生态”方向演进。

🏛️ 第一阶段：基础设施与微内核体系 (Core Foundation & Infra)
目标：搭建极其健壮的底层地基，确保组件解耦、状态持久、性能极致与云端不乱不死。

- [x] 1.1 异步事件总线 (Event Bus)：基于类型的发布/订阅，支持跨线程安全投递 (publish_threadsafe)。
- [x] 1.2 微内核与动态装载 (Registry)：支持基于 config.yaml 的插件动态实例化与上下文注入。
- [x] 1.3 核心契约机制 (Ports)：定义 IProvider, IRisk, IBroker 等 Protocol 接口，实现依赖倒置。
- [x] 1.4 全局时钟体系 (Time Clocks)：彻底解决“时空错配”，支持回测快进与物理世界实盘双模式。
- [x] 1.5 时空记忆数据库 (Memory SQLite)：开启 WAL 模式，将 AI 决策逻辑链、订单流与资产流水结构化落盘。全面确立 Unix Float 时间戳为底层唯一标准，消灭跨时区与 Pandas 字符串解析引发的“时空错乱”。
- [x] 1.6 移动端战略指挥室 (Notification Gateway)：全异步 Webhook 引擎，突破国内安全关键词拦截，实现飞书/钉钉实盘战报推送。
- [x] 1.7 云端不死守护进程 (Systemd Daemon)：在 Linux VPS 构建原生守护进程，实现开机自启、崩溃秒级拉起、后台静默运行。
- [x] 1.8 极速增量发布流 (Rsync Deploy)：编写 deploy.sh，实现本地到云端的单键秒级热更新，物理隔离并保护云端实盘数据。
- [ ] 1.9 核心演算路径底座重写 (Rust / Cython Acceleration)
  - 痛点：面临每秒数万 Tick 的极端行情时，Python 的 GIL 锁会引发微秒级堆积延迟。
  - 演进：将最耗时的特征提取 (FeatureEngine) 和事件派发 (EventBus) 使用 Rust 或 Cython 重写并编译为扩展库，在不改变 AI 上层逻辑的前提下，将系统吞吐量拉升 50-100 倍。

📡 第二阶段：感知引擎与数据瀑布 (Perception & Data Pipelines)
目标：打破数据壁垒，实现从结构化量价数据到非结构化另类数据的全天候多维感知。

- [x] 2.1 模拟与回测数据源 (Mock & CSV)：沙盒连通性验证与真实历史分时切片重放。
- [x] 2.2 雅虎实时数据源 (YFinance)：利用 asyncio.to_thread 隔离同步爬虫，保障主循环无阻塞。
- [x] 2.3 富途高频实盘网关 (Futu Quote)：直连底层 C++ 隧道，实现毫秒级真实 Tick 监听与防腐层无缝穿透。
- [x] 2.4 物理记忆热机引擎 (Warm-up Engine)：开机瞬间自动拉取底层历史 K 线填充滑动窗口，完美消除盘中重启后的 AI 认知盲区。
- [x] 2.5 智能端点路由与持久化熔断 (OpenBB)：实现二维路由矩阵与 24 小时状态冷却锁，应对外部 API 严苛限流。
- [x] 2.6 自动除权除息与复权引擎 (Corporate Actions & Price Adjustment)
  - 痛点：分红派息导致的股价跳空会引发 AI 的“暴跌幻觉”，造成毁灭性误判。
  - 演进：接入复权因子数据。在接收历史 K 线或跨日 Tick 时，自动清洗并修正价格曲线，确保 AI 看到的永远是平滑真实的资产成长轨迹。
- [x] 2.7 非结构化另类数据流 (Unstructured Alternative Data)
  - 痛点：K 线反映滞后，无法捕捉突发新闻与情绪。
  - 演进：引入 NLP 数据泵。接入财联社、SEC 财报 (Edgar) 或 X (Twitter) 财经流，发布 NewsEvent。让 AI 大脑秒级阅读新闻并判断多空情绪，实现“基本面 + 技术面”双击。
- [x] 2.8 NLP 情感与技术面特征的时间对齐机制 (Data Alignment)
  - 痛点：新闻是离散的（随时发生），K 线是连续的（每 5 分钟）。当 AI 拿到切片时，怎么知道这条新闻对当前的 K 线还有没有效？
  - 演进：引入“特征衰减机制 (Decay Factor)”。一条利好新闻的权重应该随着时间推移呈指数级下降，直到被市场消化。

💼 第三阶段：资产管理与订单闭环 (Ledger & Execution)
目标：实现“发出指令-智能执行-账本结算-终极对账”的绝对闭环。

- [x] 3.1 内存影子账本 (Memory Portfolio)：实时记录持仓与可用资金，内置费率模型扣除摩擦成本。
- [x] 3.2 富途执行网关 (Futu Broker)：对接 OpenD，安全下发真实交易指令。
- [x] 3.3 账户状态绝对同步 (Account Sync)：利用券商后端作为“绝对真理锚点”，重启瞬间同步真实资金与持仓。
- [x] 3.4 孤儿挂单回收系统 (Orphan Orders)：开机自动扫描并接管券商端遗留的活跃未成交订单。
- [x] 3.5 异步成交回报解析 (Fill Listener)：跨线程拦截券商成交回执，转换为 FillEvent 形成执行闭环。
- [x] 3.6 智能拆单与算法交易 (Smart Execution Algos - TWAP/VWAP)
  - 痛点：资金体量增大后，单笔大额市价单会砸穿买卖盘，产生巨大滑点损失。
  - 演进：开发算法执行模块。当 AI 下达大额订单时，自动拆分为几十个小单，利用时间加权 (TWAP) 或成交量加权 (VWAP) 算法隐蔽吃货，将市场冲击成本降至最低。
- [x] 3.7 凯利公式与动态资产配置 (Dynamic Kelly Sizing)
  - 痛点：固定数量买入模式极度缺乏资金效率。
  - 演进：根据 AI 的“置信度”及策略历史胜率/盈亏比，动态套用凯利公式（$f^* = \frac{bp - q}{b}$）或马科维茨模型计算最优注码。极高胜率重拳出击，模糊机会轻仓试错。
- [x] 3.8 盘末绝对对账与审计守护 (EOD Reconciliation & Settlement)
  - 痛点：长期运行导致的微小滑点和网络舍入误差会引发“账本漂移”。
  - 演进：每日凌晨自动下载券商官方日结单，与本地 SQLite 逐笔哈希比对。自动生成平账补丁 (Adjustment Entry)，确保次日开盘前账本 100% 绝对纯净。
  - [x] 定义 `AccountSyncEvent` 数据模型。
  - [x] 在 `FutuBroker` 中实现定时/触发式账户查询机制，并发布同步事件。
  - [x] 改造 `MemoryPortfolio`，实现 `on_account_sync` 监听器，执行账本强覆盖与误差 (Drift) 计算。
  - [x] 将 `MemoryPortfolio` 的实例引用安全地挂载到 `SystemContext` 中，使得 `RiskManager` 可以快速、无延迟地读取当前持仓快照，以配合规则验证。
- [x] 3.9 订单生命周期与复杂微观执行 (Order Lifecycle & Micro-structure)
  - 痛点：目前我们只处理了最简单的市价单 (Market Order)，且假设一击必中。如果在真实盘口遇到部分成交 (Partial Fill)、挂单被拒 (Rejected) 或停牌撤单 (Canceled)，系统账本会立刻错乱。
  - 演进：引入高级订单类型（跟踪止损 Trailing Stop、限价单 Limit Order），并建立完整的订单状态机 (Pending -> Submitted -> PartialFilled -> Filled/Canceled)。

🛡️ 第四阶段：极客级风控与可视化 (Risk Defense & Analytics)
目标：建立多重装甲门防御极端行情，并提供科幻级的实盘遥测反馈。

- [x] 4.1 漏斗式防弹风控 (Simple Risk)：实现“高频发单冷却锁”、“禁止裸卖空法则”，强制阻断 AI 幻觉下单。
- [x] 4.2 高阶资金防护锁 (Advanced Risk)：单日最大回撤拔网线机制、单一标的极值仓位锁 (Position Sizing)。
  - [x] 引入 VaR 风险价值模型。
  - [x] 动态对冲机制: 实现基于反指 ETF (SQQQ/7500.HK) 的自动保护伞，抵御系统性崩盘。
- [x] 4.3 盘后资产可视化 (Performance Tracker)：彻底摒弃内存列表缓顾，改为关机时直连 DB 提取全量时序数据。异步挂载 YFinance 拉取基准指数 (如 ^HSI)，实现异构时间轴智能对齐与时区剥离。实时计算 Alpha 超额收益与最大回撤 (MDD)，输出机构级暗黑风双曲线战报。
- [x] 4.4 防吸费智能生物钟 (Smart Scheduler)：向系统注入全球交易所作息表，休市期物理切断 AI 唤醒脉冲，保护大模型 Token 余额。
- [x] 4.5 全息实盘监控大屏 (Live Telemetry Dashboard)
  - 痛点：终端日志枯燥，盘中缺乏对健康度与资金流的全局直观感知。
  - 演进：开发基于 Streamlit/Grafana 的 Web 监控组件。实时读取本地 DB，渲染暗黑风大屏：动态净值跳动、多空比例轮盘、以及 AI 实时决策思维链滚动台。
- [x] 4.6 风控管线重构 (Risk Pipeline)
  - [x] 废弃单体 `SimpleRisk`，建立 `RiskManager` 管线引擎。
  - [x] 实现 `BaseRiskRule` 抽象类。
  - [x] 开发 `NakedShortRule` (防裸空模块)，需要注入或共享 Portfolio 状态查询能力。
  - [x] 开发 `FrequencyLimitRule` (防高频抽风模块)，利用内存 LRU Cache 记录下单频率。
- [ ] 4.7 系统级硬件与网络遥测 (System Observability)
  - 痛点：大屏现在只展示了“业务指标”（赚了多少钱），但不知道“系统健康度”。如果 VPS 内存泄漏被 OOM 杀掉，或者富途 API 延迟飙升到 2000ms，AI 还在按旧价格下单。
  - 演进：在 Dashboard 中增加系统遥测面板（CPU/RAM 负载、API 往返延迟、EventBus 队列积压长度）。

🧠 第五阶段：AI 大脑与投研决策 (AI Agent & Strategy)
目标：构建具备独立思考、自省能力、以及宏观视野的高维度智能体矩阵。

- [x] 5.1 AI 意识流执行中枢 (AIAgentStrategy)：漏斗式唤醒器（时间+异动双轨驱动），解析大模型意图并生成 SignalEvent。
- [x] 5.2 深度特征工程引擎 (Feature Engine)：将 Tick 转化为 SMA 多空排列、动量、成交量激增比 (Volume Surge) 等高维金融语义特征。
- [x] 5.3 AI Skill 原子工具箱 (Agentic Tools)：为模型配备外部工具（如 get_financial_report, search_macro_news），实现从被动预测向主动投研的 Agent 跨越。
  - [x] EarningsHacker: 接入财报日历，自动解析 PDF 财报与预期差。
  - [x] MacroVigilante: 实时监控宏观指标，对冲流动性风险。
- [x] 5.4 决策血缘审计台 (Auditor)：将 AI 的 Prompt、隐层思维与最终实际盈亏关联入库，沉淀私有量化语料。
- [x] 5.5 RAG 驱动的自我反思网络 (Self-Reflective RAG Evolution)
  - 痛点：大模型每次推理缺乏连续记忆，无法从过去的亏损中吸取教训。
  - 演进：引入向量数据库 (sqlite-vec)。盘后复盘自动提取经验并向量化。交易前通过 RAG 检索相似历史情境作为 Context 喂给 AI，实现“吃一堑长一智”。
- [x] 5.6 多智能体议会制协同 (Multi-Agent Swarm Architecture)
  - 痛点：单一模型存在幻觉和独裁偏差风险。
  - 演进：实例化“技术分析师”、“宏观基本面分析师”与“风控审查官”。触发交易前进行后台高速辩论 (Debate)，满足绝对多数法则后方可下单，指数级提升胜率。
- [x] 5.7 宏观市场状态机与自适应切换 (Macro Regime Detection)
  - 痛点：无视牛熊周期、一招鲜吃遍天下的策略最终都会失效。
  - 演进：利用 HMM 或大模型分析 VIX/美债收益率等全局指标，实时判定当前市场状态（牛市高波/熊市低波/震荡）。动态切换底层特征参数与最大暴露仓位。

🌍 第六阶段：全球化拓展与截面多因子 (Global Expansion & Alpha)
目标：突破单一市场，融合传统量化因子与 AI 降维打击，并引入期权防弹衣。

- [x] 6.1 全局智能数据网关 (Data Gateway)：打破硬编码。基于配置实现“资产类别-场景”二维路由矩阵，统一收拢所有 Provider 进行动态分发。
- [x] 6.2 纳斯达克双轨引擎 (US Market Expansion)：引入前缀智能路由 (HK./US.)，对接美股上下文，实现日夜不休的跨市场套利。
- [ ] 6.3 全市场截面数据流 (Cross-Sectional Bus)：数据流升级为“全市场横截面 Bar 快照”，提供排名计算底座。
- [ ] 6.4 101 Alphas 矩阵引擎 (WorldQuant 101)：将《101 Formulaic Alphas》硬编码为高阶矩阵算子，执行每日批量计算。
- [ ] 6.5 因子降维与 AI 融合 (Factor-AI Fusion)：利用 PCA 将海量微弱 Alpha 因子降维为高维市场情绪特征，输入 AI 大脑做终极多空判定。
- [ ] 6.6 期权与衍生品对冲网络 (Options & Derivatives Hedging)
  - 痛点：单做多头现货，夏普比率存在物理极限，无法抵抗系统性大跌。
  - 演进：接入期权链数据与希腊字母计算引擎。当重仓现货时，自动买入对应比例 Put Option 进行 Delta 中性对冲，实现稳取 Alpha 的绝对防弹衣。
  - [ ] 实现 Options_Sizer：在高胜率信号下，自动执行“期权替代正股”策略，榨取 Gamma 收益。
- [ ] 6.7 接入 Microsoft Qlib 深度学习量化框架 (Microsoft Qlib Integration)
  - 痛点：目前系统缺乏系统性的海量因子挖掘与端到端深度学习模型（如 LightGBM, Transformer 等）的标准化训练管线。
  - 演进：引入 Qlib 作为因子计算与模型预训练底层引擎，与现有 EventBus 和微内核架构融合，实现“Alpha 挖掘 - 模型预测 - 信号生成”的全链路打通。
  - [ ] Qlib 基础数据转换适配器 (Data Adapter)：在系统中构建转换组件，将本地 SQLite 或 CSV 历史数据自动化转存为 Qlib 的高性能二进制数据格式 (`.bin`)，支持日线与分钟级数据。
  - [ ] 截面因子库与特征工程 (Feature/Alpha Engineering)：利用 Qlib 的 `DataHandler` 和 `ExpressionOps`，规模化计算并体系化管理标准 Alpha 因子集（如 Alpha158、Alpha360 等），替代原有的零散因子。
  - [ ] AI 模型离线训练管线 (Offline Training Pipeline)：打通 Qlib 内置的机器学习/深度学习模型（如 LightGBM, GRU, ALSTM），构建完整的“模型定义 -> 数据切分 -> 离线训练 -> 回测评估”工作流。
  - [ ] 实盘推理与信号网关 (Real-time Inference Gateway)：开发专属 Agent 或 Provider，支持盘中实时接收截面 Tick/Bar 快照灌入 Qlib，在线拉取模型并输出预测打分 (Prediction Score)，无缝转换为系统的 `SignalEvent` 下发至执行层。

🔬 第七阶段：高保真回测平行宇宙 (High-Fidelity Backtest Engine)
目标：在沙盒中以 10000 倍速重演历史，保证 0 未来函数与极其苛刻的真实环境拟真。

- [ ] 7.1 事件驱动回测引擎 (EDA Backtester)：复用现存总线与策略逻辑，仅替换底层时钟与数据源，确保回测与实盘代码 100% 同源，消灭回测造假。
  - [ ] 时空重播引擎: 完美模拟 10 档买卖盘滑点与 50ms 网络延迟。
  - [ ] 经验验证器: 跑通“反思-优化-再回测”的闭环，量化“反思能力”对收益的实际贡献率。
- [ ] 7.2 撮合引擎滑点与延迟模拟 (Matching Engine Simulator)：引入基于历史十档盘口 (Order Book) 的真实撮合模拟与网络延迟惩罚，压测真实夏普比率。

🧬 第八阶段：自我进化与私有模型 (LLMOps)
目标：摆脱外部通用大模型依赖，训练出完全契合个人交易哲学的私有量化金融大模型，并建立极低成本的算力调度网管。

- [ ] 8.1 自动化数据飞轮 (Data Flywheel)：利用 5.4 阶段沉淀的血缘审计数据自动清洗，构建高质量 SFT 监督微调数据集。
- [ ] 8.2 持续预训练与微调 (Continuous Fine-Tuning)：利用云端 GPU 算力，每月定期对基础模型 (Llama/Qwen) 进行 LoRA 微调，内化量化直觉。
- [ ] 8.3 私有模型边缘部署 (Local Edge Deployment)：通过 vLLM/Ollama 将微调后的专属模型部署于本地局域网，实现零网络延迟的纯本地决策，保障国防级数据隐私。
- [ ] 8.4 算力路由与降本增效工厂 (LLM Cost-Ops & Batch Pipeline)
  - 痛点：随着系统长期运行，底层海马体回填与盘后情绪因子分析将消耗海量 Token，且极易触发 API 429 熔断；实盘中长篇的系统提示词（如历史教训）导致每次推理的 Input 成本居高不下。
  - 演进：实现大模型请求的“冷热物理分离”。对非实时任务开启批量离线加工，对实盘高频任务启用上下文缓存，将系统整体 LLM 开销压缩 50%~80%。
  - [ ] 构建异步批处理工厂 (Batch API Pipeline)：重构 backfill_reflections.py 与盘末研报脚本。实现将千万条待复盘数据打包为 .jsonl 格式，提交至各大模型厂商的 Batch 队列。通过异步轮询 (Polling) 捕获完成状态，并执行数据库批量更新 (Bulk Upsert)，享受 50% 账单折扣与百万级绝对并发额度。
  - [ ] 实盘上下文缓存封印 (Context Caching)：在 AIAgentStrategy 中，针对“CIO 议长”或“风控官”那些庞大且不频繁变动的 RAG 记忆提示词，调用大模型的 Cache API 将其固化在云端内存中，将实盘 Input Token 费用降低 90%，并加速 TTFT (首字输出时间) 至百毫秒级。
  - [ ] 智能模型路由网关 (Dynamic Model Routing)：基于任务权重自动切流。例如：实盘决策自动路由至智商最高的 Claude-3.5-Sonnet 或 DeepSeek-Coder；盘后打标签、写摘要等流水线脏活，自动降级路由至极致便宜的 Gemini-Flash-Lite 批处理通道。

🏆 第九阶段：多策略赛马与资管生态 (Tournament & Allocation)
目标：从“单兵作战”进化为“多基金经理矩阵”的现代资管模式。

- [ ] 9.1 动态策略赛马机制 (Strategy Tournament System)
  - 痛点：单点押注模型失效风险高。
  - 演进：解耦资金与策略。并行运行 10+ 异构 AIAgentStrategy（激进型/动量型/多模型）。引入“资本分配官”，基于近 14 日实盘夏普动态分配资金，优胜劣汰，自动切断劣势策略资金流。

💬 第十阶段：大语言模型原生操作系统 (LLM OS & ChatOps)
目标：颠覆传统命令行与看板界面，实现科幻级的人机自然语言交互。

- [ ] 10.1 自然语言量化终端 (ChatOps Interface)
  - 痛点：查日志与 SQL 交互门槛高、效率低。
  - 演进：在飞书/钉钉部署“双向交互大模型 Bot”。支持用户用自然语言对系统下发指令（如：“汇报本周亏损原因”、“立刻平仓所有科技股”）。Bot 自动转译为 SQL 提取数据或系统内核调用，实现宛如 JARVIS 般的终极数字助手。

------------

🗺️ 量化系统宏观 ROADMAP (更新版)
📌 v0.1 - Chaos (混沌)：走通单线程基础链路。（✅ 已完成）
📌 v0.2 - Matrix (母体)：事件驱动架构与多数据源异步网关。（✅ 已完成）
📌 v0.3 - Awakening (觉醒)：Futu v10 引擎升级 + AI 决策、交易执行与盘后 Alpha 结算全闭环。（✅ 已完成）
📌 v0.4 - Evolution (进化)：引入 SQLite-Vec 向量检索，实现 AI 盘后反思与 RAG 经验记忆。（✅ 已完成）
📌 v0.5 - Telemetry (全知)：全息战略指挥室大屏、双 Y 轴波动归因与券商真实账本对齐。（✅ 已完成）
📌 v0.6 - Aegis & Swarm (神盾与蜂群)：RiskPipeline 管线化风控、凯利公式动态仓位与多智能体议会制博弈。（✅ 已完成）
📌 v0.6.3 权力平衡 —— 实现“黑天鹅预言家”的一票否决权。（✅ 已完成）
📌 v0.6.4: 注码革命 —— 结合 AI 置信度与凯利公式动态计算股数。（✅ 已完成）
📌 v0.6.5: 情绪感官 —— 让“嗅探犬”阅读新闻流并影响决策。（✅ 已完成）
📌 v0.7 - Micro-structure (微观世界)：高级订单管理状态机、部分成交处理与 TWAP/VWAP 隐蔽执行算法。（✅ 已完成）
📌 v0.8 - Multiverse (平行宇宙)：高保真事件驱动回测引擎，实现 100% 盘实同源的 10000 倍速时空回放。
📌 v0.9 - WorldQuant (截面猎手)：全球跨市场路由拓展，融合 101 传统量价 Alpha 因子与 AI 大模型。
📌 v1.0 - Singularity (奇点)：利用私有血缘审计数据微调个人专属量化大模型 (Local LLMOps)，实现完全脱机的全自动资管生态。

------------

📌 v0.6 核心目标：

将系统从“单脑裸奔”升级为“多脑协商 + 动态仓位 + 绝对风控”。

⚔️ 重点开发任务 (Sprint Backlog)：

风控管线重构 (4.6)：彻底废弃硬编码的单体风控，实现 RiskPipeline。我们要把“最大回撤强制平仓”、“单日最大亏损拔网线”做成独立的可插拔 Rule。

凯利公式与动态注码 (3.7)：这是资金曲线起飞的关键。AI 不能再每次只买固定的股数了。我们要将 AI 的 Confidence (置信度) 与 $f^* = \frac{bp - q}{b}$ 公式结合。置信度 90% 重仓出击，置信度 55% 只买一手试水。

多智能体议会制协同 (5.6)：剥离单一的 DeepSeek，引入“角色扮演”。
Agent A (技术狂)：专看 MA/MACD/RSI。
Agent B (宏观面)：专看 AKShare 新闻和板块资金流。
Agent C (议长)：整合 A 和 B 的意见，得出最终结论。如果 A 和 B 严重分歧，直接输出 HOLD。

🎯 Phase 1 (v0.6.1): 三巨头内阁 (The Triumvirate)
目标：重构底层代码结构，跑通“并发思考 -> CIO 裁决”的基础骨架，解决目前的“精神分裂”问题。
参与角色（权重最高，永远唤醒）：

🕵️‍♂️ 趋势交易员 (Weight: 0.9, Temp: 0.2)：核心进攻手。

🧙‍♂️ 均值回归师 (Weight: 0.7, Temp: 0.1)：核心防守手（防追高）。

⚖️ CIO 议长 (Temp: 0.1)：汇总报告，强制 JSON 输出。

✅ 本阶段交付与可见效果：

日志中不再是一个混杂的 Prompt，而是清晰地打印出：“Trend Agent 建议买入；Reversion Agent 警告 RSI 超买；CIO 综合判定为 HOLD”。

API 并发调用成功，总耗时控制在 3 秒以内。

🎯 Phase 2 (v0.6.2): 幕僚长机制与动态唤醒 (Dynamic Routing)
目标：引入 Chief of Staff 路由引擎，降低非必要 Token 消耗，并引入“按需唤醒”的特种兵。
新增角色：
4. 🤖 幕僚长 (非 LLM 规则引擎)：负责判断行情特征，点名唤醒 Agent。
5. 🦅 突破狙击手 (Weight: 0.8, Temp: 0.4)：休眠状态。只有当 Volume_Surge > 2.0（成交量放大两倍）时，幕僚长才会唤醒它。

✅ 本阶段交付与可见效果：

在平时无聊的震荡市，日志显示只有“趋势”和“均值”两个探员在巡逻（省钱）。

当某只股票突然放量拉升时，日志会高亮显示：🚨 幕僚长检测到异常巨量，[突破狙击手] 已被紧急唤醒加入议会！，随后狙击手发出一击必杀的买入信号。

🎯 Phase 3 (v0.6.3): 一票否决权与极端防御 (The Veto Power)
目标：赋予特定角色越权能力，测试架构对极端危险的阻断能力。
新增角色：
6. 🧛‍♂️ 黑天鹅预言家 (Weight: 1.0, Temp: 0.0, VETO: True)：绝对冷静。只看波动率和连续阴线。
7. 🧠 海马体管理员 (RAG 检索器)：将历史教训以报告形式提交给 CIO。

✅ 本阶段交付与可见效果：

触发历史相似亏损场景，或者大盘暴跌时，即使“趋势交易员”疯狂看多，日志中也会打出：🛑 [黑天鹅预言家] 行使一票否决权！CIO 被迫终止买入计划。

🎯 Phase 4 (v0.6.4): 发散思维与文本情绪 (Creative Wing)
目标：引入高 Temperature 角色，让系统具备阅读新闻和“捕风捉影”的能力。
新增角色：
8. 📣 情绪嗅探犬 (Weight: 0.5, Temp: 0.8)：权重不高，但极具想象力。当系统接收到含有该股票名称的外部新闻时被唤醒。

✅ 本阶段交付与可见效果：

当接入 AKShare 的个股新闻时（例如“苹果放弃造车”），嗅探犬能用极富情感和发散性的语言生成报告：“此消息将极大释放苹果的现金流，转向 AI，情绪极度看涨！”

虽然嗅探犬很激动，但由于其 Weight（0.5）低于趋势交易员（0.9），你可以从日志中观察到 CIO 是如何“安抚情绪，结合量价做出最终理性判断”的。

------------

💡 "架构的本质是控制复杂度，而在量化交易中，最优雅的控制是让每一行代码只做它该做的事。" —— Quant Engine Design Philosophy
