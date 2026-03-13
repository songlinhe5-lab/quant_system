import logging
import time
from typing import Optional
from src.plugins.domain_ports import IPortfolioService
from src.plugins.domain_events import OrderRequestEvent
from src.core.component import BaseComponent
from src.core.models import SignalEvent, PortfolioSnapshotEvent

logger = logging.getLogger("KellySizer")

class KellyPositionSizer(BaseComponent):
    """
    🧮 凯利资金分配引擎 (Kelly Position Sizer v4.0)
    职责：
    1. 拦截 AI 大脑发出的抽象 SignalEvent。
    2. 结合 AI 置信度与当前全局总资产，运用凯利公式动态计算注码。
    3. 将信号转化为具象的 OrderRequestEvent 送入 RiskPipeline。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("KellyPositionSizer", {})
        # --- 凯利公式核心参数 ---
        # 预估盈亏比 (Reward-to-Risk Ratio)，短线一般设为 1.5 到 2.0
        # 预估盈亏比 (b): 假设每次交易承担 1% 亏损，期望获取 1.5% 利润
        self.win_loss_ratio = config.get("win_loss_ratio", 1.5)
        # 凯利乘数: 默认使用 1/4 凯利 (Quarter Kelly)，防止回撤过大
        self.kelly_fraction_multiplier = config.get("kelly_fraction_multiplier", 0.25)
        # LLM 置信度校准因子 (0.0~1.0)
        # 如果 DeepSeek 说 90% 胜率，我们打个 5 折，实际按 70% 算：0.5 + (0.9 - 0.5)*0.5 = 0.7
        self.calibration_factor = self.context.config.get("llm_calibration", 0.5)
        # 单股最大仓位暴露上限 (例如不超过总资产的 30%)
        self.max_exposure_pct = config.get("max_exposure_pct", 0.30)

    async def startup(self):
        # 订阅由 AIAgentStrategy 发出的抽象信号
        self.event_bus.subscribe(SignalEvent, self._on_signal)
        logger.info(f"🧮 凯利资金分配引擎 (Kelly Sizer) 已挂载 | 模式: {self.kelly_fraction_multiplier} Kelly | 预估盈亏比: {self.win_loss_ratio}")
        
    async def shutdown(self):
        logger.info("🧮 凯利资金分配引擎已下线。")
        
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

    async def _on_signal(self, event: SignalEvent):
        """核心计算逻辑：将 Signal(信号) 转化为 OrderRequest(权重请求)"""
        # 🌟 修复幽灵 Bug：兼容 Enum 和 String
        # action_str = event.action.name if hasattr(event.action, 'name') else str(event.action)
        # if action_str not in ["BUY", "SELL"]:
        #     return

        # 1. 拦截低迷置信度
        if event.confidence_score < 50.0:
            logger.debug(f"🧮 [{event.symbol}] AI 置信度 {event.confidence_score}% 过低，Sizer 拒绝分配资金。")
            return

        # 2. 置信度校准 (LLM Overconfidence 校准)
        raw_prob = event.confidence_score / 100.0
        p_calibrated = 0.5 + (raw_prob - 0.5) * self.calibration_factor
        p = max(0.01, min(p_calibrated, 0.99))
        q = 1.0 - p

        # 3. 标准凯利公式 f* = (bp - q) / b
        f_star = (self.b_ratio * p - q) / self.b_ratio

        if f_star <= 0:
            logger.debug(f"🧮 [{event.symbol}] 凯利公式算得负期望 (f*={f_star:.2f})，Sizer 拒绝下注。")
            return

        # 4. 分数凯利与极值限制
        actual_weight = f_star * self.kelly_fraction
        actual_weight = min(actual_weight, self.max_weight_per_trade)

        allocated_cash = self.current_equity * actual_weight

        logger.info(
            f"🧮 [资金分配] {event.symbol} | 置信度: {event.confidence_score}% -> 校准胜率: {p*100:.1f}% | "
            f"凯利权重: {actual_weight*100:.1f}% | 计划动用: HK${allocated_cash:,.2f}"
        )

        # 5. 发出 OrderRequestEvent (强制使用系统时间与源追踪)
        price = getattr(event, 'current_price', 0.0) 
        req_event = OrderRequestEvent(
            symbol=event.symbol,
            action=event.action, # 强制传字符串给下游
            target_weight=actual_weight,
            confidence=event.confidence_score,
            current_price=price,
            timestamp=self.context.now_ts,
            source_plugin="KellySizer"
        )
        self.event_bus.publish(req_event)