import logging
import asyncio
from typing import Dict
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import OrderEvent, FillEvent, OrderState, TickEvent
from src.core.ports import IBroker

logger = logging.getLogger("sim_broker")

class SimBroker(IBroker):
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        # 券商需要知道最新价格才能撮合订单
        self.latest_prices: Dict[str, float] = {}
        # 模拟手续费率 (万分之五)
        self.commission_rate = 0.0005

    async def startup(self) -> None:
        """生命周期钩子：挂载监听器"""
        # 1. 监听行情，更新本地撮合价格簿
        self.event_bus.subscribe(TickEvent, self.on_tick)
        # 2. 监听真实订单，执行撮合
        self.event_bus.subscribe(OrderEvent, self.submit_order)
        logger.info("🏦 模拟券商通道已就绪，当前手续费率: 0.05%")

    async def shutdown(self) -> None:
        logger.info("🏦 模拟券商通道已关闭。")

    async def on_tick(self, event: TickEvent) -> None:
        """维持最新的价格快照，用于模拟市价单成交"""
        self.latest_prices[event.entity.symbol] = event.entity.price

    async def submit_order(self, order: OrderEvent) -> bool:
        """核心逻辑：模拟撮合成交"""
        if self.context.is_halted():
            logger.warning(f"🚨 交易所已熔断，订单 {order.event_id} 被拒绝！")
            return False

        logger.info(f"📤 [券商接收] 收到订单: {order.action.name} {order.quantity}股 {order.symbol}")
        
        # 模拟网络延迟和撮合时间 (10-50毫秒)
        await asyncio.sleep(0.02)
        
        # 获取最新价格，如果没有则默认失败
        fill_price = self.latest_prices.get(order.symbol)
        if not fill_price:
            logger.error(f"❌ 无法获取 {order.symbol} 最新市价，撮合失败。")
            order.state = OrderState.FAILED
            return False

        # 计算手续费
        turnover = fill_price * order.quantity
        commission = turnover * self.commission_rate

        # 生成成交回报
        fill_event = FillEvent(
            event_id=f"FILL_{order.event_id}",
            source_plugin="SimBroker",
            order_id=order.event_id,
            symbol=order.symbol,
            action=order.action,
            filled_quantity=order.quantity,
            filled_price=fill_price,
            commission=commission
        )
        
        logger.info(f"✅ [券商成交] {order.symbol} 以 {fill_price:.2f} 撮合成功，手续费: ${commission:.2f}")
        
        # 更新订单状态并抛出成交回报
        order.state = OrderState.FILLED
        self.event_bus.publish(fill_event)
        
        return True

    async def cancel_order(self, order_id: str) -> bool:
        """模拟撤单逻辑（暂不实现复杂的订单簿管理）"""
        return True