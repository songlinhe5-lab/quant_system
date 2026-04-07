# 🏦 如何接入新券商

本指南解释如何通过实现 `IBrokerService` 接口来添加对新券商或加密货币交易所的支持。

## 1. `IBrokerService` 接口

所有券商插件必须实现 `src/plugins/domain_ports.py` 中定义的抽象方法。

```python
from src.plugins.domain_ports import IBrokerService
from src.core.models import OrderEvent, Position

class MyCustomBroker(IBrokerService):
    async def place_order(self, order: OrderEvent) -> str:
        """将系统 OrderEvent 转换为券商 API 调用。"""
        pass
        
    async def get_positions(self) -> List[Position]:
        """从券商获取实时持仓。"""
        pass
        
    async def cancel_order(self, order_id: str) -> bool:
        pass
```

## 2. 处理回调

券商使用 WebSocket 或 webhook 报告订单成交情况。你的券商插件必须将这些外部消息转换为系统的 `FillEvent`，并将其发布到事件总线 (Event Bus)。

```python
from src.core.models import FillEvent

# 在你的 websocket 监听器中：
fill_event = FillEvent(
    symbol="AAPL",
    filled_price=150.50,
    filled_quantity=100,
    # ...
)
self.event_bus.publish(fill_event)
```

## 3. 注册券商

将你的新券商添加到 `plugins` 初始化流水线中，以便系统在启动时加载它。