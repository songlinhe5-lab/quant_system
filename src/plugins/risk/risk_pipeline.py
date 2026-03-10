import logging
from typing import Dict, List
from src.core.component import BaseComponent
from src.core.models import OrderRequestEvent, OrderEvent, ActionType, PortfolioSnapshotEvent, AccountSyncEvent

# 导入刚才剥离的规则库
from src.plugins.risk.rules import OrderContext, BaseRiskRule, FrequencyLimitRule, CapitalSizingRule, NakedShortRule

logger = logging.getLogger("RiskPipeline")

class RiskPipeline(BaseComponent):
    """
    极客级风控管线引擎 (RiskManager)
    基于责任链模式，动态调度并执行独立的风控法则。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("RiskPipeline", {})
        cooldown = config.get("cooldown_seconds", 60)
        
        # 实例化防御法则链
        self.rules: List[BaseRiskRule] = [
            FrequencyLimitRule(cooldown_seconds=cooldown),
            CapitalSizingRule(),
            NakedShortRule()
        ]
        
        # 账本状态缓存
        self.total_assets = 1000000.0
        self.cash = 1000000.0
        self.positions: Dict[str, int] = {}
        
        # 🌟 动态获取系统的 Lot Sizes 字典
        # 如果系统中配置了 global_lot_sizes，则优先使用；否则使用空字典，由下游规则兜底
        self.lot_sizes = self.context.config.get("system", {}).get("lot_sizes", {})

    async def startup(self) -> None:
        self.event_bus.subscribe(PortfolioSnapshotEvent, self._on_snapshot)
        self.event_bus.subscribe(AccountSyncEvent, self._on_account_sync)
        self.event_bus.subscribe(OrderRequestEvent, self._handle_order_request)
        logger.info(f"🛡️ 终极风控引擎已上线 | 成功装载 {len(self.rules)} 重防御法则。")

    async def _on_snapshot(self, event: PortfolioSnapshotEvent):
        self.total_assets = event.total_assets
        self.cash = event.cash

    async def _on_account_sync(self, event: AccountSyncEvent):
        self.positions = event.positions
        self.total_assets = event.total_assets
        self.cash = event.cash

    async def _handle_order_request(self, event: OrderRequestEvent):
        symbol = event.symbol
        # 兼容处理 Action 的 Enum 幽灵 Bug
        action_str = event.action.name if hasattr(event.action, 'name') else str(event.action)
        
        # 💡 在每次处理请求前，尝试更新最新的 lot_sizes (兼容动态加载)
        current_lot_sizes = getattr(self.context, 'lot_sizes', self.lot_sizes)
        
        # 1. 实例化贯穿管线的上下文包裹 (Context)
        ctx = OrderContext(
            request=event,
            cash=self.cash,
            total_assets=self.total_assets,
            positions=self.positions,
            lot_sizes=current_lot_sizes, # 将最新的规格表注入管线
            current_time=self.context.now_ts
        )
        
        # 2. 🚦 开启责任链核查
        for rule in self.rules:
            rule.evaluate(ctx)
            if ctx.is_rejected:
                rule_name = rule.__class__.__name__
                logger.warning(f"⛔ [风控熔断] {symbol} 被 [{rule_name}] 拦截 | 原因: {ctx.reject_reason}")
                return
                
        # 3. 🟢 全盘通过，签发最终物理订单
        order_action = ActionType.BUY if action_str == "BUY" else ActionType.SELL
        
        final_order = OrderEvent(
            timestamp=self.context.now_ts,
            source_plugin="RiskPipeline",
            signal_id=event.event_id if event.event_id is not None else "", 
            symbol=symbol,
            action=order_action,
            quantity=ctx.approved_shares,
            price=event.current_price
        )
        
        logger.info(
            f"🎯 [指令签发] {symbol} {action_str} | 目标权重: {event.target_weight*100:.1f}% -> "
            f"管线最终核准: {ctx.approved_shares} 股 | 送往交易所！"
        )
        
        self.event_bus.publish(final_order)