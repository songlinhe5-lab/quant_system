# 目录
src/core/: 存放系统的“心脏”，包括异步总线、契约法典和记账沙盒。

src/plugins/: 划分为 10 个子领域，每个领域都是一个物理隔离的沙盒。

main.py: 未来的组装流水线。

# TODO

第一阶段：基础设施与内核骨架 (Core Foundation)
目标：搭建项目根目录结构，定义核心契约，跑通内存事件总线。

[x] 1.1 环境初始化：创建目录结构，初始化 requirements.txt (aiohttp, pydantic, pyyaml) 及 .env。

[x] 1.2 内核实体定义：在 src/core/models.py 定义 TickEvent, SignalEvent, OrderEvent, FillEvent (基于 Pydantic)。

[x] 1.3 核心契约编写：在 src/core/ports.py 中定义各插件的 Protocol 接口（IProvider, IRisk, IBroker 等）。

[x] 1.4 异步总线实现：编写 src/core/event_bus.py，支持基于类型的异步发布/订阅。

[x] 单测：编写 test_event_bus.py，验证事件能正确派发到多个订阅者。

[x] 1.5 插件加载器：实现 src/core/registry.py，支持根据 config.yaml 动态实例化插件并注入 context。

第二阶段：数据上游与感知系统 (Upstream & Perception)
目标：实现第一个 Provider，让系统拥有实时行情。

[x] 2.1 模拟行情插件：开发 src/plugins/providers/mock_provider.py 用于回测测试。

[ ] 2.2 雅虎数据源实现：开发 src/plugins/providers/yfinance_provider.py，集成 aiohttp 异步拉取行情。

[ ] 2.3 数据防腐层 (ACL)：在 Provider 内部实现 Pydantic 校验，过滤异常 Tick 值。

[ ] 单测：验证数据源在网络断开时能正确抛出异常并触发重连机制。

[ ] 2.4 全局时钟插件：实现 src/plugins/time_clocks/，区分“实时模式”与“回测快进模式”。

第三阶段：风控防火墙与记账本 (Defensive Systems)
目标：在订单发出前，先建立“最后一道防线”。

[x] 3.1 记账本实现：开发 src/plugins/portfolio/mem_portfolio.py，记录持仓与可用资金。

[ ] 3.2 全局熔断插件：实现 src/plugins/system/kill_switch.py，支持手动或异常自动停止交易。

[x] 3.3 基础风控插件：实现 src/plugins/risk/simple_risk.py。

[ ] 规则 A：单票仓位上限拦截。

[ ] 规则 B：账户总回撤阈值拦截。

[ ] 单测：构造超额买入信号，验证 Risk 插件能否正确拦截并阻止 OrderEvent 生成。

第四阶段：交易分析大脑 (AI & Strategy Brain)
目标：实现逻辑决策层，将 Tick 转化为 Signal。

[ ] 4.1 传统信号转换器：实现一个基于双均线或 RSI 的简单 Strategy 插件，验证整链路流转。

[ ] 4.2 AI Agent 引擎：开发 src/plugins/ai_agents/llm_decision.py，接入 Claude/GPT 的 API。

[ ] 4.3 AI Skill 工具箱：实现 src/plugins/ai_skills/，为 AI 提供查行情、查持仓的原子化能力。

[ ] 4.4 决策血缘审计：实现 src/plugins/observers/auditor.py，将 AI 的推理过程（Prompt）与最终订单关联存储。

[ ] 集成测试：从 Mock Tick 开始，模拟 AI 思考 -> 产出信号 -> 通过风控 -> 生成订单的全流程。

第五阶段：执行端与实盘打通 (Execution & Deployment)
目标：对接真实券商 API，完成闭环。

[ ] 5.1 模拟执行器：实现 src/plugins/brokers/sim_broker.py，模拟撮合滑点和佣金。

[ ] 5.2 富途网关接入：开发 src/plugins/brokers/futu_broker.py，对接 FutuOpenD 接口。

[ ] 5.3 生产环境部署：编写 main.py 启动脚本，配置系统服务 (Systemd) 实现故障自启动。

[ ] 5.4 无人值守监控：对接 Telegram/微信通知插件，实时上报 FillEvent 和 Risk 拦截日志。