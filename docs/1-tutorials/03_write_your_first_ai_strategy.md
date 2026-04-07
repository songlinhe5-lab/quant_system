# 🧠 实战演练：编写你的第一个 AI 量化策略

现在你已经理解了事件总线，接下来我们将编写系统中最有价值的资产：一个由大语言模型（LLM）驱动的量化交易策略。

## 1. 继承基础策略组件

在 `src/plugins/strategies/` 目录下创建一个新文件 `my_first_ai_strategy.py`。

我们继承 `BaseComponent`，并订阅行情事件。

```python
import logging
from src.core.component import BaseComponent
from src.core.models import TickEvent, SignalEvent, ActionType
import time

logger = logging.getLogger("MyFirstAIStrategy")

class MyFirstAIStrategy(BaseComponent):
    plugin_id = "MyFirstAIStrategy"

    def on_init(self) -> None:
        # 获取配置，限制多久让大模型思考一次（防破产）
        self.cooldown_seconds = 300 
        self.last_thought_time = 0

    async def startup(self) -> None:
        self.event_bus.subscribe(TickEvent, self.on_tick)

    async def shutdown(self) -> None:
        self.event_bus.unsubscribe(TickEvent, self.on_tick)

    async def on_tick(self, event: TickEvent) -> None:
        now = time.time()
        # 冷却期拦截：5 分钟内不重复思考
        if now - self.last_thought_time < self.cooldown_seconds:
            return

        self.last_thought_time = now
        await self.think_and_trade(event)
```

## 2. 让 AI 大脑开始思考

接下来，我们编写 `think_and_trade` 函数。我们将从系统上下文中提取大模型客户端，向它发送当前的行情，并解析它的决策。

```python
    async def think_and_trade(self, event: TickEvent):
        symbol = event.entity.symbol
        price = event.entity.price

        # 1. 提取全局大模型客户端 (这里假设我们在 config 中配置了 gemini)
        llm = self.context.llm_clients.get("gemini")
        if not llm:
            logger.error("未找到 LLM 客户端！")
            return

        # 2. 构建 Prompt
        prompt = f"""
        你是一个极其保守的交易员。
        当前标的: {symbol}
        当前价格: {price}
        
        如果价格看起来是个好买点，请严格只回复 "BUY"。
        如果你觉得风险大，请严格只回复 "WAIT"。
        不要回复任何其他标点符号或文字。
        """

        # 3. 异步调用大模型
        logger.info(f"🤔 正在呼叫 AI 交易员分析 {symbol}...")
        decision = await llm.generate(prompt)
        decision = decision.strip().upper()

        logger.info(f"🤖 AI 决策: {decision}")

        # 4. 转化为交易信号 (SignalEvent) 并抛给总线
        if decision == "BUY":
            signal = SignalEvent(
                timestamp=self.context.now_ts,
                source_plugin=self.plugin_id,
                symbol=symbol,
                action=ActionType.BUY,
                suggested_quantity=10, # 建议买入 10 股
                confidence_score=85.0,
                rationale="AI 觉得这是个好买点。"
            )
            # 发送给风控官 (RiskPipeline) 进行审核
            self.event_bus.publish(signal)
            logger.info("🚀 信号已发射！等待风控审核...")
```

## 3. 挂载并运行

在 `config.yaml` 的 `plugins.strategies` 中注册你的新策略。运行 `main.py`，你将看到你的专属 AI 交易员开始接管市场！