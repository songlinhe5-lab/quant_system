import logging
import asyncio
from typing import Dict, Any, List, Optional
from src.core.component import BaseComponent
from src.core.models import StockEntity, TickEvent
from src.plugins.domain_events import HistoryDataRequestEvent, MacroRegimeChangeEvent, MarketHistoryEvent, SubscribeRequestEvent
from src.plugins.domain_ports import IRegimeEvaluator
from src.plugins.strategies.feature_engine import FeatureEngine

logger = logging.getLogger("MacroRegimeEngine")

# ==========================================
# 📐 轨道一：纯数学与统计评估器 (高内聚基座)
# ==========================================
class MathRegimeEvaluator(IRegimeEvaluator):
    """
    基于 VIX (恐慌指数) 和 SPY (标普500) 的经典量化状态划分器。
    执行极速 O(1) 运算，是宏观状态机最坚实的物理底座。
    """
    @property
    def name(self) -> str:
        return "Math_Threshold_Evaluator"

    async def evaluate(self, current_regime: str, latest_features: Dict[str, Dict[str, Any]], now_ts: float) -> Optional[str]:
        spy_features = latest_features.get("US.SPY")
        vix_features = latest_features.get("US.^VIX")

        # 数据尚未就绪时，保持当前状态
        if not spy_features or not vix_features:
            return None

        vix_price = vix_features.get("current_price", 0.0)
        spy_trend = spy_features.get("Trend_Status", "UNKNOWN")

        # 🛡️ 状态界定法则 (Regime Definitions)
        
        # 1. 崩盘态：VIX 狂飙突破 30，且大盘趋势向下
        if vix_price >= 30.0 and spy_trend == "DOWN_TREND":
            return "BEAR_CRASH"
            
        # 2. 震荡态：VIX 处于 18 到 30 之间的活跃区
        elif 18.0 <= vix_price < 30.0:
            return "VOLATILE_CHOP"
            
        # 3. 牛市态：VIX 低于 18 (情绪稳定)，且大盘处于均线之上
        elif vix_price < 18.0 and spy_trend == "UP_TREND":
            return "BULL_TREND"
            
        # 4. 混沌转换期：大盘下跌但 VIX 还没恐慌，或者大盘上涨但 VIX 异常偏高
        else:
            return "MACRO_TRANSITION"

# ==========================================
# ⚙️ 核心引擎：宏观状态机
# ==========================================
class MacroRegimeEngine(BaseComponent):
    plugin_id = "MacroRegimeEngine"

    """
    宏观状态机 (Macro Regime Engine)
    通过监控大盘 (SPY) 和恐慌指数 (VIX) 的走势，将市场划分为离散的宏观状态。
    这是风控和策略倾斜的最高指挥棒。
    """
    def on_init(self) -> None:
        self.macro_symbols = ["US.SPY", "US.^VIX"]
        self.current_regime = "MACRO_TRANSITION"  # 默认混沌态，最安全
        
        # 引擎专属的独立特征处理器 (用于计算 SPY 的 MA 和 Trend)
        self.feature_engine = FeatureEngine(max_window=20)
        self.latest_features: Dict[str, Dict[str, Any]] = {}
        
        # 装载策略模式评估器
        self.evaluators: List[IRegimeEvaluator] = [MathRegimeEvaluator()]
        
        self.running = False
        self._check_task = None
        self.check_interval = 60.0  # 每 60 秒做一次宏观大局观判定

    async def startup(self) -> None:
        self.running = True
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history)
        
        logger.info(f"🌍 宏观状态引擎点火！初始气候: [{self.current_regime}]")
        
        # 🌟 核心改造：引擎自己申请订阅标的，无需依赖外部 config.yaml
        self.event_bus.publish(SubscribeRequestEvent(
            source_plugin=self.plugin_id,
            timestamp=self.context.now_ts,
            symbols=self.macro_symbols
        ))

        # 🌟 核心改造：请求历史数据以冷启动 FeatureEngine，防止刚开机时无法判定
        for sym in self.macro_symbols:
            self.event_bus.publish(HistoryDataRequestEvent(
                source_plugin=self.plugin_id,
                timestamp=self.context.now_ts,
                symbol=sym,
                timeframe="5M",
                limit=100
            ))
        
        if not self._check_task or self._check_task.done():
            self._check_task = asyncio.create_task(self._regime_pulse_loop())

    async def shutdown(self) -> None:
        self.running = False
        if self._check_task and not self._check_task.done():
            self._check_task.cancel()
        logger.info("🌍 宏观状态引擎安全静默。")

    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if symbol not in self.macro_symbols: return
            
        latest = event.entity
        if latest.price <= 0: return
        
        features = self.feature_engine.push_and_extract(latest)
        if features:
            features["current_price"] = latest.price
            self.latest_features[symbol] = features

    async def on_market_history(self, event: MarketHistoryEvent):
        if event.symbol not in self.macro_symbols: return
        if hasattr(self.feature_engine, "bulk_load"):
             self.feature_engine.bulk_load(event.symbol, event.data)
             
        if event.data:
            # 🌟 核心修正：使用标准的 StockEntity 替代原来 hacky 的匿名类型构造
            latest_mock_tick = StockEntity(
                symbol=event.symbol,
                price=float(event.data[-1].get("close_price", 0.0)),
                volume=int(event.data[-1].get("volume", 0)),
                timestamp=float(event.data[-1].get("timestamp", 0.0)),
                engine="MacroRegimeHistory"
            )
            features = self.feature_engine.push_and_extract(latest_mock_tick)
            if features:
                features["current_price"] = latest_mock_tick.price
                self.latest_features[event.symbol] = features

    async def _regime_pulse_loop(self):
        await asyncio.sleep(5) # 给历史数据加载留点时间
        while self.running:
            try:
                if len(self.latest_features) == len(self.macro_symbols):
                    new_regime = None
                    rationale_logs = []
                    
                    for evaluator in self.evaluators:
                        proposed_regime = await evaluator.evaluate(
                            self.current_regime, self.latest_features, self.context.now_ts
                        )
                        if proposed_regime and proposed_regime != self.current_regime:
                            new_regime = proposed_regime
                            rationale_logs.append(f"{evaluator.name} => {new_regime}")
                            break 

                    # 触发全局广播跃迁
                    if new_regime and new_regime != self.current_regime:
                        old_regime = self.current_regime
                        self.current_regime = new_regime
                        
                        vix_val = self.latest_features.get("US.^VIX", {}).get("current_price", 0.0)
                        spy_trd = self.latest_features.get("US.SPY", {}).get("Trend_Status", "UNKNOWN")
                        rationale = " | ".join(rationale_logs)
                        
                        logger.warning(f"🔔 [宏观跃迁] 气候改变: {old_regime} ➔ 【{new_regime}】! (VIX: {vix_val:.2f}, SPY: {spy_trd})")
                        
                        event = MacroRegimeChangeEvent(
                            timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                            old_regime=old_regime, new_regime=new_regime,
                            vix_level=vix_val, spy_trend=spy_trd, rationale=rationale
                        )
                        self.event_bus.publish(event)
                        
            except Exception as e:
                logger.error(f"宏观心跳异常: {e}", exc_info=True)
            await asyncio.sleep(self.check_interval)