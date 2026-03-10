# src/plugins/brokers/sim_broker.py
import logging
import time
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import OrderEvent, FillEvent, TickEvent, ActionType

logger = logging.getLogger("sim_broker")

class SimBroker:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        self.commission_rate = 0.0005  # 万分之五手续费
        self.current_prices = {}       # 👈 记录最新真实价格

    async def startup(self) -> None:
        # 订阅订单事件和行情事件
        self.event_bus.subscribe(OrderEvent, self.on_order)
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info(f"🏦 模拟券商通道已就绪，当前手续费率: {self.commission_rate * 100}%")

    async def shutdown(self) -> None:
        pass

    async def on_tick(self, event: TickEvent) -> None:
        # 👈 实时更新券商的内部报价牌
        self.current_prices[event.entity.symbol] = event.entity.price

    async def on_order(self, event: OrderEvent) -> None:
        # 🌟 极简且纯正的事件驱动：直接用订单里传过来的价格！
        # 如果是 0，再用券商自己记录的当前盘口兜底
        execute_price = event.price if event.price > 0 else self.current_prices.get(event.symbol)
               
        if not execute_price:
            logger.warning(f"⚠️ 券商没拿到 {event.symbol} 的最新报价，拒绝撮合！")
            return
        
        # 计算交易金额和手续费
        trade_value = execute_price * event.quantity
        commission = trade_value * self.commission_rate
        
        # 发送成交回报
        fill_event = FillEvent(
            timestamp=self.context.now_ts,
            source_plugin="SimBroker",
            order_id=event.event_id if event.event_id is not None else "",
            symbol=event.symbol,
            action=event.action,
            filled_quantity=event.quantity,
            filled_price=execute_price,
            commission=commission
        )
        
        logger.info(f"✅ [券商成交] {event.symbol} 以 {execute_price:.2f} 撮合成功，手续费: ${commission:.2f}")
        self.event_bus.publish(fill_event)