import logging
import time
from src.plugins.domain_events import OrderRequestEvent
from src.core.component import BaseComponent
from src.core.models import SignalEvent, PortfolioSnapshotEvent

logger = logging.getLogger("KellySizer")

class KellyPositionSizer(BaseComponent):
    """
    动态资金分配官：基于带校准的分数凯利公式 (Fractional Kelly Criterion)
    """
    def on_init(self) -> None:
        # --- 凯利公式核心参数 ---
        # 预估盈亏比 (Reward-to-Risk Ratio)，短线一般设为 1.5 到 2.0
        self.b_ratio = self.context.config.get("kelly_b_ratio", 1.5)
        
        # 分数凯利乘数 (Fractional Multiplier)，用于降低波动率，通常用 1/4 (0.25)
        self.kelly_fraction = self.context.config.get("kelly_fraction", 0.25)
        
        # LLM 置信度校准因子 (0.0~1.0)
        # 如果 DeepSeek 说 90% 胜率，我们打个 5 折，实际按 70% 算：0.5 + (0.9 - 0.5)*0.5 = 0.7
        self.calibration_factor = self.context.config.get("llm_calibration", 0.5)
        
        # 单次最大仓位限制 (硬防护)
        self.max_weight_per_trade = self.context.config.get("max_weight_per_trade", 0.3) # 最高 30%
        
        # 内部状态缓存
        self.current_equity = 1000000.0 # 默认资金，会被真实快照覆盖

    async def startup(self):
        # 监听资产快照，时刻掌握家底
        self.event_bus.subscribe(PortfolioSnapshotEvent, self._on_snapshot)
        # 监听 AI 的交易信号
        self.event_bus.subscribe(SignalEvent, self._on_signal)
        logger.info("🧮 凯利资金分配引擎 (Kelly Sizer) 已挂载 | 模式: 1/4 Kelly | 预估盈亏比: 1.5")
        
    async def shutdown(self):
        logger.info("🧮 凯利资金分配引擎已下线。")

    async def _on_snapshot(self, event: PortfolioSnapshotEvent):
        """实时更新当前帝国总资产"""
        self.current_equity = event.total_assets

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