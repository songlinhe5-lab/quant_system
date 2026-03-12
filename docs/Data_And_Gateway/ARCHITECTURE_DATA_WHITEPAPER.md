🌌 Quant Empire - 架构演进与状态流转白皮书

一、 数据库是否应该作为 Broker 到 Agent 的桥梁？

结论：绝对不可以。数据库（持久化层）是系统的“旁观者”和“归档档案馆”，而不是“实时通信的桥梁”。

1. 传统反模式 (数据库作为桥梁)

流程：FutuBroker 收到成交 -> 写入 SQLite/Redis -> AIAgentStrategy 每隔 1 秒去查询 SQLite/Redis 获取最新仓位。

致命缺陷：

延迟极高：磁盘 I/O 加上轮询间隔，会导致毫秒级甚至秒级的延迟。在这个间隙，行情可能已经瞬息万变。

锁竞争 (Lock Contention)：高频 Tick 触发时，读写锁会严重拖垮系统性能。

2. 现代机构级模式 (事件总线作为唯一桥梁)

流程：FutuBroker 收到成交 -> 向 EventBus 广播 FillEvent 和 PositionSyncEvent。

多路分发 (解耦)：

AIAgentStrategy 监听到事件 -> 纳秒级更新自己内存中的 self.positions (用于极速决策)。

DataRecorder (数据库管家) 监听到同一个事件 -> 异步写入 SQLite (用于盘后分析和系统重启后的状态恢复)。

优势：Agent 和 数据库完全物理隔离。Agent 的决策速度只受限于 CPU 和内存，达到了物理极限。

二、 内存缓存 (Memory Cache) 的定位是什么？

在当前的架构中，我们彻底抛弃了全局共享内存（self.context.global_position_cache），转向了**“本地影子状态机 (Local Shadow State)”**。

AIAgentStrategy 内部的 self.positions 就是它唯一的内存缓存。

它不需要去外部系统“拉取”缓存，而是通过倾听事件（FillEvent, PositionSyncEvent）来被动维持这个缓存的鲜活性。

这就像是在战场上：狙击手（Agent）不需要每次开枪前打电话问后勤部（Database）自己还有几发子弹。后勤部会在发配弹药时通过无线电（EventBus）告诉狙击手，狙击手自己在脑子里（Local Cache）记着即可。

三、 “事件溯源 + 本地状态机” 会导致后续架构大变动吗？

结论：不仅不会大变动，这反而是为未来“无痛演进微服务”打下的最坚实基础！

采用目前的架构，您的核心业务逻辑（ai_agent_strategy.py）已经完全做到了 “环境无关 (Environment Agnostic)”。

演进沙盘推演：从单机到分布式集群

假设半年后，您的资金体量从 100万 做到了 1000万，单台服务器的 CPU 已经算不过来海量的 Tick 数据和多个大模型的并发请求。您决定将系统拆分：

服务器 A (香港机房)：只运行 FutuBroker 负责极速连接交易所。

服务器 B (美国机房)：只运行 AIAgentStrategy 负责调用 DeepSeek。

服务器 C (阿里云)：运行数据库持久化模块。

在目前的架构下，您需要改动什么？

AIAgentStrategy 代码：一行都不用改！0 修改！

FutuBroker 代码：一行都不用改！0 修改！

唯一需要改的：将底层的 EventBus 类，从现在的 Python 内存 asyncio.Queue，替换成底层的 Kafka 或 Redis Pub/Sub 驱动。

这就是 “事件溯源 (Event Sourcing)” 的终极威力：业务组件只关心自己收到了什么事件，完全不关心事件是跨越了内存在同一个进程里传递的，还是跨越了太平洋通过光缆传递过来的。

💡 总结与架构纪律

流与状态分离：事件是流动的，状态是局部的。

单一事实来源：内存中的局部状态机只能通过 EventBus 推送的事件来变更，绝不允许跨组件直接调用。

旁路持久化：数据库默默在角落里监听一切，记录一切，但永远不介入实时的高频决策链路。