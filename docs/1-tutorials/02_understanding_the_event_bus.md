# ⚡ 核心解密：理解事件驱动与微内核架构

在开发自己的策略之前，你必须理解 Quant Empire 为什么不采用传统的“面向过程”或“定时轮询”架构，而是采用了**微内核与全异步事件总线 (Event-Driven Microkernel)**。

## 1. 什么是事件驱动架构 (EDA)？

想象一个真实的华尔街交易大厅：
1. 行情源（Provider）看到价格变化，大喊一声：“苹果现价 150！”（发布 `TickEvent`）。
2. 分析师（Strategy）听到后，思考了几秒说：“我觉得要涨，建议买入 100 股！”（发布 `SignalEvent`）。
3. 风控官（RiskPipeline）核实账本说：“资金充足，没触发黑名单，放行！”（发布 `OrderEvent`）。
4. 交易员（Broker）拿着单子去执行，成交后大喊：“买入成功！”（发布 `FillEvent`）。

在这个系统中，没有任何一个组件直接调用另一个组件的函数。它们都是互不认识的**插件 (Plugins)**，它们唯一交流的方式就是向中央的 **事件总线 (Event Bus)** 抛出和订阅事件。

这就是系统的核心防腐设计，实现了极度的解耦。

## 2. 动手写代码：创建一个最简单的行情监听插件

让我们来实战一下。在 `src/plugins/` 目录下创建一个新文件 `hello_world_plugin.py`。

```python
import logging
from src.core.component import BaseComponent
from src.core.models import TickEvent

logger = logging.getLogger("HelloWorldPlugin")

class HelloWorldPlugin(BaseComponent):
    """一个仅仅用于在控制台打印行情的演示插件"""
    plugin_id = "HelloWorldPlugin"

    async def startup(self) -> None:
        # 向总线订阅 TickEvent（行情事件）
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info("👋 Hello World 插件已挂载，正在监听市场...")

    async def shutdown(self) -> None:
        # 优雅关机时取消订阅
        self.event_bus.unsubscribe(TickEvent, self.on_tick)
        logger.info("🛑 Hello World 插件已卸载。")

    async def on_tick(self, event: TickEvent) -> None:
        # 当总线广播 TickEvent 时，这个函数就会被自动触发
        logger.info(f"📈 收到行情！标的: {event.entity.symbol}, 价格: {event.entity.price}")
```

## 3. 在配置文件中热插拔你的新插件

现在，打开项目根目录的 `config.yaml`，在 `plugins` 列表中加入你的新插件（你可以把它归类在 `observers` 或自定义分类下）：

```yaml
plugins:
  observers:
    - class: src.plugins.hello_world_plugin.HelloWorldPlugin
```

重新运行 `python main.py`，你就能看到你的插件被系统自动加载，并开始疯狂打印市场行情了！这就是微内核架构的魅力。