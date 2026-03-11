import logging
import aiosqlite
from typing import Dict, List
from src.core.component import BaseComponent
from src.core.models import OrderRequestEvent, OrderEvent, ActionType

# 导入规则库
from src.plugins.risk.rules import OrderContext, BaseRiskRule, FrequencyLimitRule, CapitalSizingRule, NakedShortRule

logger = logging.getLogger("RiskPipeline")

class RiskPipeline(BaseComponent):
    """
    极客级风控管线引擎 (RiskManager - v2.0 状态分离版)
    基于责任链模式，动态调度并执行独立的风控法则。
    不再缓存任何状态，每次发单前实时查询 SQLite 绝对真理库！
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
        
        # 🌟 删除了所有过时的 self.total_assets, self.cash 等内存缓存状态
        
        # 动态获取系统的 Lot Sizes 字典
        self.lot_sizes = self.context.config.get("system", {}).get("lot_sizes", {})

    async def startup(self) -> None:
        # 🌟 删除了对 AccountSyncEvent 和 PortfolioSnapshotEvent 的订阅
        self.event_bus.subscribe(OrderRequestEvent, self._handle_order_request)
        logger.info(f"🛡️ 终极风控引擎已上线 | 成功装载 {len(self.rules)} 重防御法则 (直连底层数据库)。")

    async def _handle_order_request(self, event: OrderRequestEvent):
        symbol = event.symbol
        # 兼容处理 Action 的 Enum 幽灵 Bug
        action_str = event.action.name if hasattr(event.action, 'name') else str(event.action)
        
        # 💡 在每次处理请求前，尝试更新最新的 lot_sizes (兼容动态加载)
        current_lot_sizes = getattr(self.context, 'lot_sizes', self.lot_sizes)
        
        # ==========================================
        # 🌟 数据库实时状态探测 (Absolute Truth)
        # ==========================================
        db_total_assets = 0.0
        db_buying_power = 0.0
        current_qty = 0
        
        try:
            if hasattr(self.context, 'db') and self.context.db:
                async with aiosqlite.connect(self.context.db.db_path) as db:
                    # 1. 查询全局购买力和总资产 (所有券商子账户之和)
                    cursor = await db.execute("SELECT SUM(total_assets), SUM(buying_power) FROM broker_accounts")
                    row = await cursor.fetchone()
                    if row and row[0] is not None:
                        db_total_assets = float(row[0])
                        db_buying_power = float(row[1])
                        
                    # 2. 查询该标的当前真实总持仓 (用于防裸空)
                    cursor = await db.execute("SELECT SUM(qty) FROM account_positions WHERE symbol = ?", (symbol,))
                    row = await cursor.fetchone()
                    if row and row[0] is not None:
                        current_qty = int(row[0])
                        
        except Exception as e:
            logger.error(f"❌ 致命错误：风控引擎无法读取底层数据库状态: {e}")
            return # 数据库断连，直接物理熔断，拒绝发单
            
        positions_dict = {symbol: current_qty}
        
        # 1. 实例化贯穿管线的上下文包裹 (Context)
        ctx = OrderContext(
            request=event,
            cash=db_buying_power,      # 🌟 使用实际购买力代替现金，更符合融资融券逻辑
            total_assets=db_total_assets,
            positions=positions_dict,  # 🌟 注入数据库查出来的真实仓位
            lot_sizes=current_lot_sizes,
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