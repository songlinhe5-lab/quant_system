import logging
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import SignalEvent, OrderEvent, OrderState
from src.core.ports import IRisk

logger = logging.getLogger("simple_risk")

class SimpleRisk(IRisk):
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        # 设定单笔最大交易股数高压线
        self.max_quantity_per_order = 1000

    async def startup(self) -> None:
        """生命周期钩子：在系统启动时挂载监听器"""
        # 核心逻辑：风控引擎专门监听“交易意图”
        async def handler(signal: SignalEvent) -> None:
            await self.check(signal)
        self.event_bus.subscribe(SignalEvent, handler)
        logger.info("🛡️ 基础风控防火墙已启动，单笔限额: 1000股。")

    async def shutdown(self) -> None:
        logger.info("🛡️ 基础风控防火墙已关闭。")

    async def check(self, signal: SignalEvent) -> bool:
        """拦截器核心逻辑"""
        logger.info(f"🔎 [风控审查] 收到交易意图: {signal.action.name} {signal.suggested_quantity}股 {signal.symbol}")
        
        # 1. 拦截规则：系统熔断检查
        if self.context.is_halted():
            logger.warning(f"🚨 [风控拦截] 系统已熔断，意图 {signal.event_id} 已被丢弃！")
            return False
            
        # 2. 拦截规则：防止乌龙指 (Fat Finger)
        if signal.suggested_quantity <= 0 or signal.suggested_quantity > self.max_quantity_per_order:
            logger.warning(f"🚨 [风控拦截] 数量违规 ({signal.suggested_quantity}股)。超过单笔上限或为负数！")
            return False
            
        # 3. 审核通过：转化为真实订单 (OrderEvent)
        logger.info("✅ [风控放行] 审查通过，签发真实订单。")
        order = OrderEvent(
            event_id=f"ORD_{signal.event_id}",
            signal_id=signal.event_id,
            source_plugin="SimpleRisk",
            symbol=signal.symbol,
            action=signal.action,
            quantity=signal.suggested_quantity,
            state=OrderState.PENDING
        )
        # 抛入总线，交给后续的 Broker（券商插件）执行
        self.event_bus.publish(order)
        return True