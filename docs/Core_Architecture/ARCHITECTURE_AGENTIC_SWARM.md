🏛️ 核心架构抽象设计 (The Swarm Architecture)
为了保证极高的灵活性，我们将摒弃之前直接在 AIAgentStrategy 里写死 _ask_trend_follower 的做法，改为面向对象（OOP）的**“注册制多态架构”**。

1. 核心属性定义
每一个 Agent（数字人）都必须继承自 BaseAgent，并拥有以下核心基因：

base_weight (基础权重 0.0 - 1.0)：CIO 在汇总意见时，给这个 Agent 报告分配的信任度。

temperature (情感度 0.0 - 1.0)：

0.0 - 0.1 (绝对严谨)：毫无幻觉，像数学家一样只陈述数据事实。（适合：风控官、均值回归师）

0.3 - 0.5 (理性推演)：允许一定的逻辑外推。（适合：趋势交易员、宏观经济学家）

0.7 - 0.9 (发散想象)：极其敏感，容易“脑补”利好利空，捕捉模糊信号。（适合：新闻情绪嗅探犬、形态识别专家）

veto_power (一票否决权)：布尔值。如果开启，一旦该 Agent 喊出 SELL/HOLD，CIO 必须强制执行。

2. 代码级架构骨架 (概念预览)
```Python
class BaseAgent(ABC):
    name: str
    temperature: float
    base_weight: float
    veto_power: bool = False

    @abstractmethod
    def should_wake_up(self, features: dict) -> bool:
        """幕僚长调用此方法：你今天需要参会吗？"""
        pass

    @abstractmethod
    async def analyze(self, symbol: str, features: dict) -> dict:
        """输出带权重的分析报告"""
        pass
```