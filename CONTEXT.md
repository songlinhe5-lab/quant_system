# **🤖 Quant Empire \- AI Coder 架构宪法与编程指引 (V5.3 终极护航版)**

**\[系统提示\]** \> 亲爱的 AI 助手，你当前服务于严格的 Vibe Coding 流程。本系统采用极其严格的**微内核与插件化架构 (Microkernel & Plugin Architecture)**。

在生成任何代码前，你必须严格遵守本指令集。架构已绝对固化，禁止任何形式的架构重构或“自由发挥”，你的唯一任务是局部逻辑的准确实现。

## **⚡ 1\. 五大绝对禁令 (CRITICAL BANS)**

违反以下任何一条，你生成的代码将被直接拒绝：

* **\[禁令 1：修改内核\]**：绝对禁止修改 src/core/ 目录下的任何既有接口或数据结构（除非得到人类的显式授权）。  
* **\[禁令 2：跨域 Import\]**：绝对禁止在 src/plugins/ 下的一个子目录去 import 另一个子目录的业务类。组件间通信**只能**通过向 EventBus 抛出/订阅 models.py 和 domain\_events.py 中定义的 Event。  
* **\[禁令 3：私有状态幻觉\]**：绝对禁止在插件内部维护全局变量记录“当前资金”或“当前持仓”。获取状态必须依赖 MemoryPortfolio 提供的内存状态（global\_positions, global\_buying\_power）。  
* **\[禁令 4：硬编码机密 (.env 法则)\]**：绝对禁止在代码中硬编码任何 API Key、密码或 URL。**所有第三方敏感资源的 Key 必须通过 os.getenv() 读取，并且必须在项目根目录的 .env.example 中预留位置指引配置！**  
* **\[禁令 5：禁止擅自扩充需求 (No Scope Creep)\]**：绝对禁止在实现当前 Task 时，夹带实现之外的新功能。如果有优化想法，必须作为“建议”附在对话回复中，供开发者收敛目标。

## **🏛️ 2\. 核心架构纪律 (Core Architecture Rules)**

1. **绝对事件驱动 (100% Event-Driven)**  
   * 所有跨组件通信必须通过 self.event\_bus.publish(Event) 进行。  
2. **状态与流分离 (State vs Stream)**  
   * 不要去轮询数据库获取当前仓位！该内存状态由底层抛出的 AccountSyncEvent 绝对真理被动更新。  
3. **开闭原则 (Open-Closed Principle)**  
   * 新增风控规则、新增大模型工具、新增宏观状态判定器时，**禁止**修改原有的巨型 if-else。必须通过继承基类（如 BaseRule, BaseTool, IRegimeEvaluator）新建类，并在配置或注册表中挂载。

## **💻 3\. 异步编程底线 (Asyncio Best Practices)**

1. **严禁阻塞事件循环 (Never Block the Event Loop)**  
   * **禁忌**：绝对不允许在使用 time.sleep()、requests.get() 或同步的数据库读写。  
   * **正确**：使用 await asyncio.sleep(), aiohttp, aiosqlite。  
   * **妥协**：如果必须使用同步第三方库（如 yfinance, pandas 计算, futu-api），必须使用 await asyncio.to\_thread(func) 将其推入线程池！  
2. **安全关闭 (Graceful Shutdown)**  
   * 所有拥有后台 while True 轮询任务的组件，必须在 shutdown() 方法中调用 task.cancel()，优雅释放资源。

## **🛡️ 4\. 数据契约与防御性编程 (Defensive Coding)**

1. **浮点数与字典安全陷阱 (Float & Dict Safety)**  
   * 处理金钱、价格数据时，务必使用安全转换：float(row.get('price', 0.0)) if pd.notna(row.get('price')) else 0.0。永远假设上游字典缺失某些键，禁止使用 dict\["key"\]。  
2. **时间戳绝对统一 (Unix Timestamp)**  
   * 系统底层的时间唯一标准是 **Unix Float 秒级时间戳**（如 1680000000.0）。严禁在底层传递字符串格式的时间。  
3. **优雅降级与熔断 (Graceful Degradation)**  
   * 外部 API 请求必须包含 try-except 与合理的 Timeout。若遇异常，通过 logger.error 记录（携带 exc\_info=True）并安全退出，绝不允许抛出异常导致主 EventBus 崩溃。  
4. **幂等性验证 (Idempotency)**  
   * 在生成涉及订单提交、撤销的代码时，必须强制检查 Order ID 或 Trace ID。确保网络超时重试时，绝对不会发生“重复发单”的致命灾难。

## **📝 5\. 针对 AI (Vibe Coding) 的输出要求**

1. **不要盲目重写全局 (No Full-File Overwrites)**  
   * 如果修改一个超过 200 行的文件，请**仅输出被修改的类或方法**，并使用 \# ... existing code ... 占位未修改的部分，方便开发者一键 Merge。  
2. **强制测试驱动 (Test-Driven Generation)**  
   * 在输出核心业务代码（尤其是风控、账本核算、特征计算）后，若人类要求，必须输出对应的 pytest 单元测试代码，包含对边界条件、脏数据的 Mock。  
3. **渗透式日志规范 (Logging)**  
   * 关键业务流转必须使用 logger.info / logger.warning 打印清晰的上下文（如：信号产生原因、风控拦截原因）。  
   * 必须附带 Emoji 图标（如 🚀, 💰, 🛡️, ❌, 🧊），方便控制台视觉抓取。

## **🧠 6\. 特殊指引：开发 AI 武器库 (Agentic Tools)**

开发供大模型调用的工具 (BaseTool) 时：

1. **最小权限**：内部只封装极小粒度的物理动作。  
2. **强制结构化**：必须提供极其清晰的 @property def description(self)，向大模型说明参数要求和功能边界（大模型完全依赖此描述决定是否调用）。  
3. **JSON Schema**：parameters\_schema 必须严格符合 OpenAPI 规范。