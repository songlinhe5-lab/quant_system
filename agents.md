🔴 最高优先级指令 (Highest Priority Directive)
本文件为 quant_system（Python 微内核量化系统）团队经验与开发规范沉淀区。每次开发/修复/上线后，必须将新架构模式、失败实验、API 踩坑、业务演变等补充到“动态记忆流”章节。

📝 代码风格与架构约束 (Code Style & Architecture)
- 强制使用 Python 3.10+，全局 type hint，Pydantic 校验所有外部数据。
- 业务全部插件化（src/plugins/），内核（src/core/）只负责事件调度与上下文，严禁业务代码入内核。
- 组件通信 100% 事件驱动（EventBus），禁止跨插件 import。
- 状态与流分离：全局状态仅由 MemoryPortfolio 被动同步，禁止插件自维护全局变量。
- 新增风控/工具/判定器，必须继承基类并注册，禁止巨型 if-else。
- 日志 logger.info/logger.warning，强制 Emoji 标记（如🛡️、🚀、❌）。
- 所有 API Key/密码/URL 必须 os.getenv() 读取，.env.example 留配置位，严禁硬编码。
- 时间戳统一 float 秒（Unix），禁止字符串时间。
- 外部 API 必须 try-except+timeout，异常 logger.error 并安全退出。
- 幂等性保障：涉及下单/撤单等操作，强制校验 OrderID/TraceID。
- 插件升级/替换无需重启主进程，配置即生效。

🛠️ 开发与测试指令 (Dev & Test Commands)
- 安装依赖：pip install -r requirements.txt
- 运行主引擎：python main.py --log-level INFO
- 启动 Dashboard：streamlit run dashboard/app.py
- 单元测试：pytest tests/，必须覆盖边界/脏数据，mock 外部依赖
- 变更后务必本地跑 pytest 全绿再提交
- .env 配置：cp .env.example .env 并补全 key

📦 提交流程规范 (PR Instructions)
- Commit/PR 标题格式：[quant_system] <Title>
- 修改业务逻辑时，必须同步更新相关测试代码
- 变更需在“动态记忆流”区块追加经验/踩坑/范式

🧠 动态记忆流 (Living Memory & Learnings)
(以下内容由 AI 智能体在历次迭代中自动追加与维护)

2026-03-12 认知更新：处理身份验证模块时，不要使用旧版的 JWT 库，本项目目前已全面迁移至 jose 库以支持边缘计算（Edge Functions）。

2026-03-15 踩坑记录：向数据库插入时间戳时，不要使用本地时间，所有传输给后端的 Date 对象必须通过 toISOString() 格式化为 UTC 时间，否则会导致 CI 流程中的时区断言失败。