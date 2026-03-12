import logging
import time
from typing import Dict, List, Any
from src.core.component import BaseComponent
from src.core.models import (
    OrderEvent, 
    ActionType, 
    AccountSyncEvent, 
    PositionSyncEvent, 
    FillEvent
)
from src.plugins.domain_events import OrderRequestEvent

# 导入规则库及其上下文
from src.plugins.risk.rules import OrderContext, BaseRiskRule, FrequencyLimitRule, CapitalSizingRule, NakedShortRule

logger = logging.getLogger("RiskPipeline")

class RiskPipeline(BaseComponent):
    """
    极客级风控管线引擎 (RiskManager - v3.0 纯净内存版)
    职责:
    1. 遵循物理隔离准则：严禁直连数据库，通过事件总线维护影子状态。
    2. 零延迟核查：基于内存状态执行责任链法则核查。
    3. 订单签发：审核通过后，将 Request 转化为正式的 Order。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("RiskPipeline", {})
        cooldown = config.get("cooldown_seconds", 60)
        
        # 1. 实例化防御法则链 (职责链模式)
        self.rules: List[BaseRiskRule] = [
            FrequencyLimitRule(cooldown_seconds=cooldown),
            CapitalSizingRule(),
            NakedShortRule()
        ]
        
        # 2. 🛡️ 影子状态机 (内存缓存)
        # 不再依赖外部数据库，风控只相信自己监听到的事实
        self.total_assets = 0.0
        self.buying_power = 0.0
        self.positions: Dict[str, int] = {}
        
        # 获取系统手数配置表
        self.lot_sizes = self.context.config.get("system", {}).get("lot_sizes", {})

    async def startup(self) -> None:
        # 1. 订阅业务请求事件
        self.event_bus.subscribe(OrderRequestEvent, self._handle_order_request)
        
        # 2. 🌟 订阅状态同步事件：用于维持影子状态机的“绝对真理”
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.subscribe(PositionSyncEvent, self.on_position_sync)
        
        # 3. 🌟 订阅成交回报事件：用于维持影子状态机的“即时增量”
        self.event_bus.subscribe(FillEvent, self.on_fill)
        
        logger.info(f"🛡️ 影子风控引擎已就绪 | 法则数量: {len(self.rules)} | 状态维护: 内存同步模式")
        
    async def shutdown(self) -> None:
        logger.info("🛡️ 风控引擎已安全脱钩。")

    # ==========================================
    # 📥 状态更新层 (影子账本维护)
    # ==========================================
    async def on_account_sync(self, event: AccountSyncEvent):
        """全量同步资金状态"""
        data = event.account_data
        self.total_assets = float(data.get("total_assets", 0.0))
        self.buying_power = float(data.get("buying_power", 0.0))
        logger.debug(f"🛡️ [影子账本] 资金对齐完成 | 购买力: ${self.buying_power:,.2f}")

    async def on_position_sync(self, event: PositionSyncEvent):
        """全量同步持仓明细"""
        # 注意：这里需要累加多个子账户的持仓
        new_pos = {}
        for p in event.positions:
            sym = p.get("symbol")
            qty = int(p.get("qty", 0))
            if sym:
                new_pos[sym] = new_pos.get(sym, 0) + qty
        
        self.positions.update(new_pos)
        logger.debug(f"🛡️ [影子账本] 持仓对齐完成 | 标的数量: {len(self.positions)}")

    async def on_fill(self, event: FillEvent):
        """增量更新持仓（解决成交后的即时状态漂移）"""
        sym = event.symbol
        qty = event.filled_quantity
        if event.action == ActionType.BUY:
            self.positions[sym] = self.positions.get(sym, 0) + qty
        elif event.action == ActionType.SELL:
            self.positions[sym] = max(0, self.positions.get(sym, 0) - qty)

    # ==========================================
    # 🚦 核心风控逻辑
    # ==========================================
    async def _handle_order_request(self, event: OrderRequestEvent):
        symbol = event.symbol
        action_str = event.action.name if hasattr(event.action, 'name') else str(event.action)
        
        # 🌟 核心修复：防除零预检
        # 如果当前价格为 0 或负数，直接熔断，防止后续 CapitalSizingRule 计算股数时崩溃
        if event.current_price <= 0:
            logger.error(f"❌ [风控熔断] {symbol} 价格异常 ({event.current_price})，拦截 {action_str} 请求")
            return
        
        # 获取动态 lot_sizes
        current_lot_sizes = getattr(self.context, 'lot_sizes', self.lot_sizes)
        
        # 🌟 零延迟读取内存影子状态
        current_qty = self.positions.get(symbol, 0)
        
        # 1. 实例化风控上下文 (严格匹配 rules.py 的构造函数)
        ctx = OrderContext(
            request=event,
            cash=self.buying_power,      # 使用影子购买力
            total_assets=self.total_assets, # 使用影子总资产
            positions={symbol: current_qty},# 注入影子持仓
            lot_sizes=current_lot_sizes,
            current_time=self.context.now_ts
        )
        
        # 2. 执行责任链法则核查
        for rule in self.rules:
            rule.evaluate(ctx)
            if ctx.is_rejected:
                rule_name = rule.__class__.__name__
                logger.warning(f"⛔ [风控拦截] {symbol} 被 [{rule_name}] 拒绝 | 原因: {ctx.reject_reason}")
                return
                
        # 3. 🟢 审核通过，签发最终物理订单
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
            f"🎯 [风险审查通过] {symbol} {action_str} | "
            f"影子核准: {ctx.approved_shares} 股 | 正在推向执行层..."
        )
        
        self.event_bus.publish(final_order)