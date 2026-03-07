# src/plugins/risk/simple_risk.py
import logging
import time
from src.core.event_bus import EventBus
from src.core.context import SystemContext
# 👈 注意这里引入了 FillEvent
from src.core.models import SignalEvent, OrderEvent, FillEvent, ActionType

logger = logging.getLogger("simple_risk")

class SimpleRisk:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        self.max_order_qty = 1000
        
        # 👈 核心重构：风控引擎的“影子账本”，彻底与其他插件解耦！
        self.shadow_positions = {}
        self.shadow_cash = 100000.0  # 假设初始资金为10万

    async def startup(self) -> None:
        self.event_bus.subscribe(SignalEvent, self.on_signal)
        self.event_bus.subscribe(FillEvent, self.on_fill) # 👈 监听成交回报，自己记账
        logger.info(f"🛡️ 基础风控防火墙已启动 (影子账本独立防线版)。")

    async def shutdown(self) -> None:
        pass

    async def on_fill(self, event: FillEvent) -> None:
        """同步更新风控的影子账本"""
        trade_value = event.filled_price * event.filled_quantity
        
        if event.symbol not in self.shadow_positions:
            self.shadow_positions[event.symbol] = 0
            
        if event.action == ActionType.BUY:
            self.shadow_cash -= (trade_value + event.commission)
            self.shadow_positions[event.symbol] += event.filled_quantity
        else: # SELL
            self.shadow_cash += (trade_value - event.commission)
            self.shadow_positions[event.symbol] -= event.filled_quantity

    async def on_signal(self, event: SignalEvent) -> None:
        """处理 AI 发来的交易信号"""
        # 👈 直接从自己的影子账本里取数据，速度极快，不依赖任何人！
        current_pos = self.shadow_positions.get(event.symbol, 0)
        current_cash = self.shadow_cash

        # 🚨 规则 1：禁止裸卖空 (没有持仓绝对不允许卖！)
        if event.action == ActionType.SELL and current_pos < event.suggested_quantity:
            logger.warning(f"🛡️ [ 协议终止 ] 违反 <禁止裸卖空> 法则。目标 {event.symbol} 仓位为 {current_pos}，无法卖出 {event.suggested_quantity} 股，已强制切断输出神经！")
            return

        # 🚨 规则 2：防止资金爆仓 (极简判断，低于 5000 块不让买)
        if event.action == ActionType.BUY and current_cash < 5000:
            logger.warning(f"🚫 [风控拦截] 现金不足！当前影子现金: ${current_cash:,.2f}，拒绝买入！")
            return

        # 验证通过，签发真实订单
        order = OrderEvent(
            event_id=f"ORD_{event.symbol}_{int(time.time()*1000)}",
            signal_id=event.event_id,  # 👈 补上这个关键的血缘追踪 ID，让订单认祖归宗！
            source_plugin="SimpleRisk",
            symbol=event.symbol,
            action=event.action,
            quantity=event.suggested_quantity,
            price=event.price  # 👈 接力传递给券商！
        )
        logger.info(f"✅ [风控放行] {event.action.name} {event.suggested_quantity}股 {event.symbol}，签发真实订单。")
        self.event_bus.publish(order)