import asyncio
from datetime import datetime
import logging
import time
from typing import Any, Dict, List, Tuple
from src.core.component import BaseComponent
from src.core.models import FillEvent, OrderEvent, ActionType
from src.plugins.domain_events import OrderRequestEvent, PortfolioRiskEvent, SystemTelemetryEvent

# 导入规则库及其上下文
from src.plugins.risk.rules import DailyDrawdownKillSwitchRule, OrderContext, BaseRule, FrequencyLimitRule, CapitalSizingRule, NakedShortRule, SymbolConcentrationRule, SystemHealthRule, VaRBasedRiskRule

logger = logging.getLogger("RiskPipeline")

class RiskPipeline(BaseComponent):
    """
    极客级风控管线引擎 (RiskManager - v4.0 黑板直读终极版)
    职责:
    1. 彻底移除自身的状态维护！不监听任何 Sync/Fill 事件。
    2. 零延迟核查：在发单瞬间，穿透读取 context.portfolio (IPortfolioService) 接口。
    3. 🌟 新增：1小时双向洗盘硬熔断 (Whipsaw VETO)
    4. 订单签发：审核通过后，将 Request 转化为正式的 Order。
    5. 实时监控全域资产回撤，触发物理级“拔网线”熔断。
    6. 引入 VaR (风险价值) 模型评估当前投资组合风险水平。
    7. 🌟 新增：驻留监控协程，每分钟向大盘广播全局 VaR 风险事件，为对冲保护伞供弹。
    8. 🔒 内存级预授权资金冻结 (Pre-Authorization Lock)，彻底根除高并发“购买力幻觉”。
    9. 🛑 50% 敞口大盘总仓位刹车 (Portfolio Kill-Switch)，防止单日并发建仓耗尽子弹。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("RiskPipeline", {})
        cooldown = config.get("cooldown_seconds", 60)
        
        self.dd_limit = config.get("daily_drawdown_limit", -0.05) 
        self.var_limit = config.get("portfolio_var_limit", 0.08) 
        
        # 🌟 极速内存账本：记录最后一次成交方向防洗盘
        self.trade_history: Dict[str, Dict[str, Any]] = {}
        self.whipsaw_cooldown_sec = config.get("whipsaw_cooldown_sec", 3600)
        
        # 🌟 新增：预授权资金冻结池: order_id -> (frozen_amount, timestamp)
        self.pending_frozen_orders: Dict[str, Tuple[float, float]] = {}
        
        # 🌟 全局仓位刹车核心元数据
        self.current_date = ""
        self.daily_buy_exposure = 0.0
        
        # 🌟 初始化状态监控
        self.start_assets_of_day = 0.0
        self.current_daily_pnl_pct = 0.0
        
        # 🌟 初始化遥测状态缓存 (由外部推流更新)
        self.cpu_usage = 0.0
        self.ram_usage = 0.0
        self.latest_net_latency = 0.0
        self.latest_proc_latency = 0.0
        
        self._running = False
        self._monitor_task = None
        
        # 实例化防御法则链
        self.rules: List[BaseRule] = [
            SystemHealthRule(max_ram_pct=90.0, max_latency_sec=2.0),
            DailyDrawdownKillSwitchRule(self.dd_limit),
            VaRBasedRiskRule(self.var_limit),
            SymbolConcentrationRule(config.get("max_symbol_weight", 0.25)),
            FrequencyLimitRule(cooldown_seconds=cooldown),
            CapitalSizingRule(),
            NakedShortRule()
        ]
        
        # 获取系统手数配置表
        self.lot_sizes = self.context.config.get("system", {}).get("lot_sizes", {})

    async def startup(self) -> None:
        # 🌟 唯一监听的事件：只等业务层发来下单请求
        self.event_bus.subscribe(OrderRequestEvent, self._handle_order_request)
        self.event_bus.subscribe(FillEvent, self._on_fill_update) # 🌟 订阅成交以对齐净值
        self.event_bus.subscribe(SystemTelemetryEvent, self._on_system_telemetry)
        logger.info(f"🛡️ 风控引擎已就绪 (无状态直读模式) | 法则数量: {len(self.rules)}")
            
        # 🌟 启动全局风险监控广播
        self._running = True
        if not self._monitor_task or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._risk_monitor_loop())

    async def shutdown(self) -> None:
        self.event_bus.unsubscribe(OrderRequestEvent, self._handle_order_request)
        self.event_bus.unsubscribe(FillEvent, self._on_fill_update) # 🌟 订阅成交以对齐净值
        self.event_bus.unsubscribe(SystemTelemetryEvent, self._on_system_telemetry)
        self._running = False
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        logger.info("🛡️ 风控引擎已下线。")
        
    async def _on_system_telemetry(self, event: SystemTelemetryEvent):
        """🌟 接收 SystemMonitorEngine 的播报，静默更新内部健康状态"""
        self.cpu_usage = event.cpu_percent
        self.ram_usage = event.ram_percent
        # 拆分为网络延迟和处理延迟，统一转换为秒
        self.latest_net_latency = event.net_latency_ms / 1000.0  
        self.latest_proc_latency = event.proc_latency_ms / 1000.0
        
    async def _risk_monitor_loop(self):
        """【对冲雷达】定期核算全局 VaR 并向总线广播"""
        await asyncio.sleep(5) # 错峰启动，等待底层加载资产
        while self._running:
            try:
                self._broadcast_risk_event()
            except Exception as e:
                logger.error(f"风控监控循环异常: {e}")
            await asyncio.sleep(60) # 每分钟评估一次全局风险
            
    def _broadcast_risk_event(self):
        """提取广播逻辑，方便压测触发"""
        if not self.context.portfolio: return
        
        total_assets = self.context.portfolio.global_total_assets
        if total_assets <= 0: return
        
        var_val = self._calculate_simple_var()
        var_ratio = var_val / total_assets
        
        event = PortfolioRiskEvent(
            timestamp=self.context.now_ts,
            source_plugin="RiskPipeline",
            total_assets=total_assets,
            buying_power=self.context.portfolio.global_buying_power,
            portfolio_var=var_val,
            var_ratio=var_ratio,
            daily_pnl_pct=self.current_daily_pnl_pct
        )
        self.event_bus.publish(event)
        
    async def _on_fill_update(self, event: FillEvent):
        """实时更新今日收益率与极速防洗盘时间戳，并释放冻结资金"""
        # 🌟 闭环：订单交割落地，释放预授权冻结资金
        if getattr(event, 'order_id', None) in self.pending_frozen_orders:
            self.pending_frozen_orders.pop(event.order_id, None)
            logger.debug(f"🔓 [风控解冻] 订单 {event.order_id} 发生交割，预授权资金已安全释放。")
            
        # 🌟 O(1) 洗盘防线记账
        self.trade_history[event.symbol] = {
            "action": event.action.name if hasattr(event.action, 'name') else str(event.action),
            "timestamp": event.timestamp if event.timestamp else time.time()
        }
        if self.context.portfolio:
            total = self.context.portfolio.global_total_assets
            if self.start_assets_of_day <= 0: self.start_assets_of_day = total
            self.current_daily_pnl_pct = (total - self.start_assets_of_day) / self.start_assets_of_day

    def _calculate_simple_var(self) -> float:
        """[动态风控] 组合 VaR 快速估算引擎"""
        if not self.context.portfolio: return 0.0
        total_assets = self.context.portfolio.global_total_assets
        cash = self.context.portfolio.global_buying_power
        risky_value = total_assets - cash
        # 启发式算法：敞口市值 * 2%日波动 * 1.65 (95%置信度)
        return risky_value * 0.02 * 1.65


    # ==========================================
    # 🚦 核心风控逻辑
    # ==========================================
    async def _handle_order_request(self, event: OrderRequestEvent):
        symbol = event.symbol
        action_str = event.action.name if hasattr(event.action, 'name') else str(event.action)
        
        # 1. 价格有效性防崩溃预检
        if event.current_price <= 0:
            logger.error(f"❌ [风控熔断] {symbol} 价格异常 ({event.current_price})，拦截 {action_str} 请求")
            return

        # 2. 接口降级保护
        if self.context.portfolio is None:
            logger.error(f"❌ [风控熔断] 资金账户 (IPortfolioService) 离线！系统处于无账本状态，拒绝任何交易指令！")
            return
        
        # 🌟 3. 洗盘熔断硬防线 (Whipsaw VETO)
        last_trade = self.trade_history.get(symbol)
        if last_trade:
            time_elapsed = time.time() - last_trade["timestamp"]
            if time_elapsed < self.whipsaw_cooldown_sec and last_trade["action"] != action_str:
                cooldown_left = int(self.whipsaw_cooldown_sec - time_elapsed)
                logger.error(
                    f"🛑 [风控硬熔断] 拒绝执行 {symbol} {action_str} 指令！\n"
                    f"原因: 距离上一笔反向操作 ({last_trade['action']}) 仅过去 {int(time_elapsed)} 秒。\n"
                    f"防洗盘机制已拦截，请等待冷却期结束 (剩余 {cooldown_left} 秒)。"
                )
                return
            
        # 🌟 日期轮转重置逻辑
        current_time = time.time()
        today_str = datetime.fromtimestamp(self.context.now_ts).strftime('%Y-%m-%d')
        if getattr(self, "current_date", "") != today_str:
            self.current_date = today_str
            self.daily_buy_exposure = 0.0
        
        # 4.1 清理超过 30 秒的僵尸冻结 (防止未成交/被拒单的资金永久锁定内存)
        self.pending_frozen_orders = {k: v for k, v in self.pending_frozen_orders.items() if current_time - v[1] < 30.0}
        
        # 4.2 计算已冻结资金总额
        total_frozen = sum(v[0] for v in self.pending_frozen_orders.values())

        # 4. O(1) 极速读取全域状态 (多账号聚合结果)
        # 直接穿透内存调用，耗时几十纳秒，告别事件同步延迟！
        global_qty = self.context.portfolio.get_global_symbol_qty(symbol)
        total_assets = self.context.portfolio.global_total_assets
        raw_buying_power = self.context.portfolio.global_buying_power
        
        # 4.3 🌟 核心拦截：扣除冻结后的真实可用购买力
        effective_buying_power = max(0.0, raw_buying_power - total_frozen)

        # 兜底警告：如果系统刚启动还没拿到券商数据
        if total_assets <= 0:
            logger.warning(f"⚠️ [风控预警] 全域资产为 0 (尚未同步或真没钱)，将以购买力 ${effective_buying_power} 强行核查。")
            total_assets = effective_buying_power
            
        current_var = self._calculate_simple_var()

        # 4. 实例化风控上下文
        current_lot_sizes = getattr(self.context, 'lot_sizes', self.lot_sizes)
        ctx = OrderContext(
            request=event,
            cash=effective_buying_power,
            total_assets=total_assets,
            positions={symbol: global_qty},  # 规则只需要知道当前标的的数量
            lot_sizes=current_lot_sizes,
            current_time=self.context.now_ts,
            daily_pnl_pct=self.current_daily_pnl_pct,
            portfolio_var=current_var,
            cpu_usage=self.cpu_usage,             # 🌟 注入系统遥测指标
            ram_usage=self.ram_usage,             # 🌟 注入系统遥测指标
            # 🌟 兼容性修复：相加作为总端到端延迟，供 SystemHealthRule 判断是否拔网线
            api_latency=self.latest_net_latency + self.latest_proc_latency,
            # 同时将细粒度指标注入上下文，供后续更高级的风控规则扩展使用
            # net_latency=self.latest_net_latency,
            # proc_latency=self.latest_proc_latency
        )
        
        # 5. 执行责任链法则核查
        for rule in self.rules:
            rule.evaluate(ctx)
            if ctx.is_rejected:
                rule_name = rule.__class__.__name__
                logger.warning(f"⛔ [风控拦截] {symbol} 被 [{rule_name}] 拒绝 | 原因: {ctx.reject_reason}")
                return
                
        # 6. 🟢 审核通过，签发最终物理订单
        order_action = ActionType.BUY if action_str == "BUY" else ActionType.SELL
        
        final_order = OrderEvent(
            timestamp=self.context.now_ts,
            source_plugin="RiskPipeline",
            # 🌟 核心修复：提取 KellySizer 传递过来的原始 signal_id，兜底取 event_id，确保血缘不被斩断！
            signal_id=getattr(event, 'source_signal_id', event.event_id or ""), 
            symbol=symbol,
            action=order_action,
            quantity=ctx.approved_shares,
            price=getattr(event, 'limit_price', event.current_price),
            order_type=getattr(event, 'order_type', 'MARKET')
        )
        
        # 强行继承事件追踪 ID
        if hasattr(event, 'event_id') and event.event_id:
            final_order.event_id = event.event_id

        # 🌟 核心增补：必须透传算法属性给后面的 SOR / TWAP 引擎
        final_order.algo_name = getattr(event, 'algo_name', 'NONE')
        final_order.metadata = getattr(event, 'metadata', {}).copy()
        final_order.parent_order_id = getattr(event, 'parent_order_id', None)
            
        # 🌟 8. 立即执行购买力物理冻结 (仅买入时扣额度)
        frozen_amount = 0.0
        if final_order.event_id is not None and order_action == ActionType.BUY:
            frozen_amount = ctx.approved_shares * final_order.price
            # 🚨 50% 大盘总仓位刹车 (Portfolio Kill-Switch)
            if self.daily_buy_exposure + frozen_amount > total_assets * 0.5:
                logger.error(
                    f"🛑 [全域资金刹车] 今日累计开仓意向 (${self.daily_buy_exposure + frozen_amount:,.2f}) "
                    f"将突破总资产 (${total_assets:,.2f}) 的 50% 保护上限！\n"
                    f"触发系统级物理熔断，已拦截 {symbol} 的 BUY 指令，防范黑天鹅集中爆仓。"
                )
                return 
            
            self.daily_buy_exposure += frozen_amount
            self.pending_frozen_orders[final_order.event_id] = (frozen_amount, current_time)
            logger.debug(f"🔒 [风控预授权] 成功冻结资金 ${frozen_amount:,.2f} (单号: {final_order.event_id}) | 当前剩余有效购买力: ${effective_buying_power - frozen_amount:,.2f}")
        
        logger.info(
            f"🎯 [风险审查通过] {symbol} {action_str} [{final_order.order_type}] | "
            f"核准: {ctx.approved_shares} 股 | 报价: ${final_order.price:,.2f} | 预扣后全局购买力: ${effective_buying_power - frozen_amount:,.2f}"
        )
        
        self.event_bus.publish(final_order)