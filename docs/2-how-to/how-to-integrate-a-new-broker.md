# 🏦 How to Integrate a New Broker

This guide explains how to add support for a new brokerage or cryptocurrency exchange by implementing the `IBrokerService` interface.

## 1. The `IBrokerService` Interface

All broker plugins must implement the abstract methods defined in `src/plugins/domain_ports.py`.

```python
from src.plugins.domain_ports import IBrokerService
from src.core.models import OrderEvent, Position

class MyCustomBroker(IBrokerService):
    async def place_order(self, order: OrderEvent) -> str:
        """Translate system OrderEvent to Broker API call."""
        pass
        
    async def get_positions(self) -> List[Position]:
        """Fetch real-time positions from the broker."""
        pass
        
    async def cancel_order(self, order_id: str) -> bool:
        pass
```

## 2. Handling Callbacks

Brokers use WebSockets or webhooks to report order fills. Your broker plugin must convert these external messages into system `FillEvent`s and publish them to the Event Bus.

```python
from src.core.models import FillEvent

# Inside your websocket listener:
fill_event = FillEvent(
    symbol="AAPL",
    filled_price=150.50,
    filled_quantity=100,
    # ...
)
self.event_bus.publish(fill_event)
```

## 3. Registering the Broker

Add your new broker to the `plugins` initialization pipeline so the system loads it on startup.
