import logging 
from typing import Optional
from src.plugins.domain_ports import IPortfolioService
from src.plugins.domain_events import MacroRegimeChangeEvent, OrderRequestEvent
from src.core.component import BaseComponent
from src.core.models import ActionType, SignalEvent
logger = logging.getLogger("KellySizer")

class KellyPositionSizer(BaseComponent):
    """
    🧮 凯利资金分配引擎 (Kelly Position Sizer v4.0)
    职责：
    1. 拦截 AI 大脑发出的抽象 SignalEvent。
    2. 结合 AI 置信度与当前全局总资产，运用凯利公式动态计算注码。
    3. 🌟 采用差额建仓 (Delta Sizing)，减去现有持仓，彻底免疫回音室越权重复加仓！
    4. 将信号转化为具象的 OrderRequestEvent 送入 RiskPipeline。
    """
    plugin_id = "KellyPositionSizer"
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("KellyPositionSizer", {})
        # --- 凯利公式核心参数 ---
        # 预估盈亏比 (Reward-to-Risk Ratio)，短线一般设为 1.5 到 2.0
        # 预估盈亏比 (b): 假设每次交易承担 1% 亏损，期望获取 1.5% 利润
        self.win_loss_ratio = config.get("win_loss_ratio", 1.5)
        
        # 基础水位参数 (作为默认值)
        # 凯利乘数: 默认使用 1/4 凯利 (Quarter Kelly)，防止回撤过大
        self.base_multiplier = config.get("kelly_fraction_multiplier", 0.25)
        # 单股最大仓位暴露上限 (例如不超过总资产的 30%)
        self.base_max_exposure = config.get("max_exposure_pct", 0.30)
        
        # 运行时动态参数
        self.current_multiplier = self.base_multiplier
        self.current_max_exposure = self.base_max_exposure
        self.current_regime = "MACRO_TRANSITION"
        
        # LLM 置信度校准因子 (0.0~1.0)
        # 如果 DeepSeek 说 90% 胜率，我们打个 5 折，实际按 70% 算：0.5 + (0.9 - 0.5)*0.5 = 0.7
        self.calibration_factor = self.context.config.get("llm_calibration", 0.5)

    async def startup(self):
        # 订阅由 AIAgentStrategy 发出的抽象信号
        self.event_bus.subscribe(SignalEvent, self.on_signal)
        self.event_bus.subscribe(MacroRegimeChangeEvent, self.on_macro_change) # 🌟 订阅大局观
        logger.info(f"🧮 凯利引擎已挂载 | 预估盈亏比: {self.win_loss_ratio}")
    
    async def shutdown(self):
        self.event_bus.unsubscribe(SignalEvent, self.on_signal)
        self.event_bus.unsubscribe(MacroRegimeChangeEvent, self.on_macro_change) # 🌟 订阅大局观
        logger.info("🧮 凯利资金分配引擎已下线。")
        
    async def on_macro_change(self, event: MacroRegimeChangeEvent) -> None:
        """基于宏观天气，自适应调节注码"""
        self.current_regime = event.new_regime
        if event.new_regime == "BULL_TREND":
            self.current_multiplier = 0.50     # 半凯利，激进进攻
            self.current_max_exposure = 0.40   # 单个标的最高允许 40% 仓位
        elif event.new_regime == "VOLATILE_CHOP":
            self.current_multiplier = 0.15     # 游击战，克制
            self.current_max_exposure = 0.15   # 降低上限
        elif event.new_regime == "BEAR_CRASH":
            self.current_multiplier = 0.0      # 直接物理熔断做多
            self.current_max_exposure = 0.0
        else: # MACRO_TRANSITION
            self.current_multiplier = self.base_multiplier
            self.current_max_exposure = self.base_max_exposure
            
        logger.info(f"⚙️ [凯利自适应] 响应 {event.new_regime} | 凯利乘数调整为: {self.current_multiplier} | 最大敞口: {self.current_max_exposure*100}%")
        
    def _get_portfolio(self) -> Optional[IPortfolioService]:
        """动态寻址资管网关"""
        if self.context.portfolio is not None:
            return self.context.portfolio
        if hasattr(self.context, 'plugins'):
            for plugin in self.context.plugins.values():
                if isinstance(plugin, IPortfolioService):
                    self.context.portfolio = plugin
                    return plugin
        return None

    async def on_signal(self, event: SignalEvent):
        """核心注码计算逻辑"""
        # 🌟 加上全局 try-except，防止内部崩溃导致断链无日志！
        try:
            logger.debug(f"📥 [KellySizer] 成功接收到来自大脑的 {event.symbol} 信号，准备计算...")
            
            portfolio = self._get_portfolio()
            if not portfolio:
                logger.error(f"🛑 [Sizer 故障] 资管网关 (IPortfolioService) 离线，无法获取总资产，丢弃信号 {event.symbol}！")
                return

            total_assets = portfolio.global_total_assets
            current_pos_qty = portfolio.get_global_symbol_qty(event.symbol)
            
            if total_assets <= 0:
                logger.error(f"⚠️ [Sizer 异常] 系统总资产为 0，拒绝计算开仓尺寸。")
                return

            action = event.action
            symbol = event.symbol
            price = event.price

            # 获取标的整手限制 (港股通常为 100，美股为 1)
            lot_size = getattr(self.context, 'lot_sizes', {}).get(symbol, 1 if symbol.startswith("US.") else 100)

            # ==========================================
            # 🔻 卖出逻辑 (清仓/减仓)
            # ==========================================
            if action == ActionType.SELL:
                if current_pos_qty <= 0:
                    logger.debug(f"⚠️ [Sizer 拦截] {symbol} 当前底仓为 0，忽略 SELL 信号。")
                    return
                
                # 对于卖出，目前采用“一键清仓”逻辑。如果需要减仓，可在此按置信度比例抛售
                target_qty = current_pos_qty
                logger.info(f"🛒 [Sizer 结算] 收到 {symbol} 卖出指令，计划全额平仓 {target_qty} 股。")
                
                self._emit_order(event, target_qty)
                return

            # ==========================================
            # 🔺 买入逻辑 (凯利动态注码)
            # ==========================================
            # 1. 提取胜率 (p): 将 AI 给出的置信度视为主观胜率 (0.0 ~ 1.0)
            p = min(max(event.confidence_score / 100.0, 0.0), 1.0)
            
            # 2. 凯利公式: f* = p - (1 - p) / b
            if p <= 0:
                kelly_f = 0.0
            else:
                kelly_f = p - ((1.0 - p) / self.win_loss_ratio)

            # 3. 如果无优势 (f* <= 0)，直接拦截不开仓
            if kelly_f <= 0.0:
                q = 1.0 - p
                logger.warning(
                    f"🛡️ [资金调度拦截] {event.symbol} 凯利公式拒绝批款，驳回本次建仓！\n"
                    f"   ├─ **诊断信息**:\n"
                    f"   │  ├─ AI信号置信度 (p): {p:.2%}\n"
                    f"   │  ├─ 失败概率 (q): {q:.2%}\n"
                    f"   │  ├─ 预设盈亏比 (b): {self.win_loss_ratio}\n"
                    f"   │  └─ 凯利公式 f* = p - q / b\n"
                    f"   └─ **计算结果**: {p:.3f} - {q:.3f} / {self.win_loss_ratio} = {kelly_f:.3f} (<= 0), 因此拒绝对赌。"
                )
                return
            
            # 🌟 使用动态宏观参数替代静态参数
            if self.current_max_exposure <= 0:
                logger.warning(f"🛑 [凯利熔断] 当前宏观状态为 {self.current_regime}，系统禁止买入动作。")
                return

            # 4. 应用安全乘数 (Quarter Kelly)
            adj_kelly_f = kelly_f * self.current_multiplier
            
            # 5. 结合硬性风控上限 (防单股过载)
            final_alloc_pct = min(adj_kelly_f, self.current_max_exposure)
                        
            # 🌟 核心升级：计算计划动用资金与【差额建仓】
            target_capital = total_assets * final_alloc_pct
            current_pos_val = current_pos_qty * price
            delta_capital = target_capital - current_pos_val
            
            # 如果当前仓位已经达到或超过该置信度要求的上限，物理阻断！
            if delta_capital <= 0:
                logger.warning(f"🛑 [Sizer 拦截] {symbol} 现有市值 (${current_pos_val:,.2f}) 已达目标配置 (${target_capital:,.2f})，拒绝回音室重复加仓。")
                return
            
            raw_qty = target_capital / price
            aligned_qty = int(raw_qty // lot_size) * lot_size

            logger.info(
                f"🧮 [凯利计算阵列 | {symbol}]\n"
                f"   ├─ 宏观气象(Regime): {self.current_regime}\n"
                f"   ├─ AI胜率(p): {p*100:.1f}% | 盈亏比(b): {self.win_loss_ratio}\n"
                f"   ├─ 理论凯利全仓: {kelly_f*100:.2f}% | 调整后注码(1/4): {adj_kelly_f*100:.2f}%\n"
                f"   ├─ 最终配置比: {final_alloc_pct*100:.2f}% (受制于风控上限 {self.current_max_exposure*100:.0f}%)\n"
                f"   ├─ 目标市值: ${target_capital:,.2f} | 现有市值: ${current_pos_val:,.2f}\n"
                f"   └─ 差额动用资金: ${delta_capital:,.2f} -> 物理转换: {aligned_qty} 股"
            )

            if aligned_qty <= 0:
                logger.warning(f"⚠️ [Sizer 资金拦截] 算得注码不足一手 ({lot_size} 股)，放弃下单。")
                return

            self._emit_order(event, aligned_qty)
            
        except Exception as e:
            logger.error(f"💥 [KellySizer 崩溃] 处理信号时发生未捕获异常: {e}", exc_info=True)
        
    def _emit_order(self, signal_event: SignalEvent, quantity: float) -> None:
        """封装并下发最终订单请求"""
        order_req = OrderRequestEvent(
            timestamp=self.context.now_ts,
            source_plugin="KellyPositionSizer",
            symbol=signal_event.symbol,
            action=signal_event.action,
            target_weight=0.0, 
            confidence=signal_event.confidence_score,
            current_price=signal_event.price
        )
        # 这样下游的 RiskPipeline 和最终的 DataRecorder(on_fill) 都能沿着这条线索追溯回 AI 记忆
        order_req.source_signal_id = getattr(signal_event, 'event_id', None) # 👈 正确做法：新增父级溯源链路
        
        # 动态挂载后续风控/券商执行所需的额外物理属性
        order_req.quantity = quantity
        order_req.order_type = getattr(signal_event, 'order_type', 'MARKET')
        # 🌟 附加修复：防止 limit_price 为 None 或 0 的情况导致市价单挂单失败
        raw_limit = getattr(signal_event, 'limit_price', None)
        order_req.limit_price = float(raw_limit) if raw_limit else signal_event.price
        # 🌟 核心修复：透传算法名称与执行时长，确保触发底层 TWAP 冰山切单引擎
        order_req.algo_name = getattr(signal_event, 'algo_name', 'NONE')
        order_req.algo_duration = getattr(signal_event, 'algo_duration', 0)
        
        order_req.rationale = f"[KellySizer] confidence={signal_event.confidence_score}%, qty={quantity}" # 👈 正确做法：新增父级溯源链路
        self.event_bus.publish(order_req)
        logger.debug(f"📤 已向风控管线投递 {signal_event.action.name} 订单意向: {signal_event.symbol} x {quantity}")