import logging
import asyncio
import json
from typing import Dict, Any, List, Optional

import pandas as pd
from src.core.component import BaseComponent
from src.core.models import StockEntity, TickEvent
from src.plugins.domain_events import (
    HistoryDataRequestEvent, 
    MacroRegimeChangeEvent, 
    MarketHistoryEvent, 
    SubscribeRequestEvent
)
from src.plugins.domain_ports import IRegimeEvaluator
from src.plugins.strategies.feature_engine import FeatureEngine

logger = logging.getLogger("MacroRegimeEngine")

# ==========================================
# 📐 轨道一：纯数学与统计评估器 (高内聚基座)
# ==========================================
class MathRegimeEvaluator(IRegimeEvaluator):
    """
    基础数学评估器：基于 VIX 绝对水位与 SPY 动量趋势
    """
    @property
    def name(self) -> str:
        return "Math_Threshold_Evaluator"

    async def evaluate(self, current_regime: str, latest_features: Dict[str, Dict[str, Any]], now_ts: float) -> Optional[str]:
        spy_features = latest_features.get("US.SPY")
        vix_features = latest_features.get("US.^VIX")

        # 数据尚未就绪时，保持当前状态，不触发变更
        if not spy_features or not vix_features:
            return None

        vix_price = float(vix_features.get("current_price", 0.0))
        if vix_price <= 0.01: return None # 拒绝异常 0 价格
        
        spy_trend = spy_features.get("Trend_Status", "UNKNOWN")
        spy_ma5 = float(spy_features.get("MA5", 0.0))
        spy_ma20 = float(spy_features.get("MA20", 0.0))

        # 🛡️ 状态界定法则 (Regime Definitions)
        
        # 1. 崩盘态 (BEAR_CRASH)：VIX 突破 30 且大盘物理破位 (MA5 < MA20)
        if vix_price >= 30.0 and spy_ma5 < spy_ma20:
            return "BEAR_CRASH"
            
        # 2. 牛市态 (BULL_TREND)：VIX 低于 22 且趋势向上
        if vix_price < 22.0 and spy_trend == "UP_TREND":
            return "BULL_TREND"
            
        # 3. 震荡态 (VOLATILE_CHOP)：高波动区间，或大盘向上但 VIX 已经开始预警
        if 22.0 <= vix_price < 30.0 or (spy_trend == "DOWN_TREND" and vix_price < 30.0):
            return "VOLATILE_CHOP"
            
        # 4. 混沌转换期 (MACRO_TRANSITION)：不满足以上条件的过渡态
        return "MACRO_TRANSITION"

# ==========================================
# ⚙️ 核心引擎：宏观状态机
# ==========================================
class MacroRegimeEngine(BaseComponent):
    """
    宏观状态引擎 (Macro Regime Engine v6.6)
    职责：
    1. 独立维护宏观基准（SPY, VIX）的物理订阅。
    2. 通过历史预热实现“启动即判定”的冷启动能力。
    3. 周期性搏动，扫描 Evaluator 矩阵并向全域广播气候变更事件。
    """
    plugin_id = "MacroRegimeEngine"

    def on_init(self) -> None:
        # 配置加载
        config = self.context.config.get("plugin_configs", {}).get("MacroRegimeEngine", {})
        self.check_interval = float(config.get("check_interval", 60.0))
        
        # 指标设定
        self.macro_symbols = ["US.SPY", "US.^VIX", "US.UUP"]
        self.current_regime = "MACRO_TRANSITION"
        
        # 引擎专属特征提取器 (独立窗口，不污染交易策略)
        self.feature_engine = FeatureEngine(max_window=100)
        self.latest_features: Dict[str, Dict[str, Any]] = {}
        
        # 装载评估器链 (支持后续热插拔 AI 评估器)
        self.evaluators: List[IRegimeEvaluator] = [MathRegimeEvaluator()]
        
        self.running = False
        self._check_task = None
        
        # 防抖逻辑：记录状态提案次数
        self._proposed_regime = None
        self._proposal_count = 0
        self._min_proposal_hits = 2  # 连续 2 次判定一致才允许跃迁
        self._is_initialized = False # 🌟 冷启动标识

    async def startup(self) -> None:
        self.running = True
        
        # 订阅核心链路
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history)
        
        logger.info(f"🌍 宏观气候雷达启动 | 监测基准: {self.macro_symbols}")
        
        # 🌟 核心能力：自发性向网关索要物理订阅，实现“气象站”物理隔离
        self.event_bus.publish(SubscribeRequestEvent(
            source_plugin=self.plugin_id,
            timestamp=self.context.now_ts,
            symbols=self.macro_symbols
        ))

        # 🌟 核心能力：请求 5 分钟历史 K 线进行瞬间预热
        for sym in self.macro_symbols:
            logger.info(f"📡 [气象预热] 正在向总线索要 {sym} 历史切片以校准气压计...")
            self.event_bus.publish(HistoryDataRequestEvent(
                source_plugin=self.plugin_id,
                timestamp=self.context.now_ts,
                symbol=sym,
                timeframe="5m",
                limit=50
            ))
        
        # 启动判别主循环
        if not self._check_task or self._check_task.done():
            self._check_task = asyncio.create_task(self._regime_pulse_loop())

    async def shutdown(self) -> None:
        self.event_bus.unsubscribe(TickEvent, self.on_tick)
        self.event_bus.unsubscribe(MarketHistoryEvent, self.on_market_history)
        self.running = False
        if self._check_task:
            self._check_task.cancel()
        logger.info("🌍 宏观气候雷达安全静默。")

    # ==========================================
    # 📥 数据摄取层 (Data Ingestion)
    # ==========================================
    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if symbol not in self.macro_symbols or event.entity.price <= 0:
            return
            
        # 实时喂给特征引擎
        features = self.feature_engine.push_and_extract(event.entity)
        if features:
            features["current_price"] = event.entity.price
            self.latest_features[symbol] = features

    async def on_market_history(self, event: MarketHistoryEvent):
        """🌟 预热数据装填：实现冷启动瞬间完成气候判定"""
        if event.symbol not in self.macro_symbols:
            return
            
        logger.info(f"🚀 [气象装填] 接收到 {event.symbol} 预热包 ({len(event.data)} 根K线)。")
        
        # 1. 批量灌入引擎
        if hasattr(self.feature_engine, "bulk_load"):
            self.feature_engine.bulk_load(event.symbol, event.data)
             
        # 2. 构造虚拟 Tick 触发一次即时特征更新，校准最新状态
        if event.data:
            last_bar = event.data[-1]
            mock_tick = StockEntity(
                symbol=event.symbol,
                price=float(last_bar.get("close_price", last_bar.get("close", 0.0))),
                volume=int(last_bar.get("volume", 0)),
                timestamp=float(last_bar.get("timestamp", self.context.now_ts)),
                engine="MacroRegimeWarmup"
            )
            features = self.feature_engine.push_and_extract(mock_tick)
            if features:
                features["current_price"] = mock_tick.price
                self.latest_features[event.symbol] = features
                logger.debug(f"📊 [气象校准] {event.symbol} 特征已对齐。")

    # ==========================================
    # 🧠 决策心脏 (The Heartbeat)
    # ==========================================
    async def _regime_pulse_loop(self):
        """定期扫描评估器矩阵，判定是否发生宏观跃迁"""
        
        while self.running:
            try:
                is_init = getattr(self, '_is_initialized', False)
                
                if len(self.latest_features) >= len(self.macro_symbols):
                    # 获取评估器意见
                    current_proposal = None
                    winning_evaluator = ""
                    
                    for evaluator in self.evaluators:
                        proposed = await evaluator.evaluate(
                            self.current_regime, self.latest_features, self.context.now_ts
                        )
                        # 🌟 核心修复点：如果是冷启动首帧(not is_init)，无视状态是否变化，强制接纳提案并广播！
                        if proposed and (not is_init or proposed != self.current_regime):
                            current_proposal = proposed
                            winning_evaluator = evaluator.name
                            break 

                    # 🌟 状态防抖优化逻辑 (Hysteresis Check)
                    if current_proposal:
                        # 🌟 核心修复：冷启动秒切 (Cold-Start Bypass)
                        # 开机首帧无需等待 60 秒的防抖确认，立刻全域广播，滋养早起的 AI 探员！
                        if not is_init:
                            self._execute_transition(current_proposal, winning_evaluator or "Initial_Sync")
                            self._proposed_regime = None
                            self._proposal_count = 0
                            self._is_initialized = True
                        else:
                            if current_proposal == self._proposed_regime:
                                self._proposal_count += 1
                            else:
                                # 提案变更，重置计数
                                self._proposed_regime = current_proposal
                                self._proposal_count = 1
                                
                            if self._proposal_count >= self._min_proposal_hits:
                                # 连续确认，执行跃迁
                                self._execute_transition(current_proposal, winning_evaluator)
                                self._proposed_regime = None
                                self._proposal_count = 0
                    else:
                        
                        if not is_init:
                            self._is_initialized = True
                            
                        # 评估结果与当前一致，或无明确提案，重置计数器
                        if self._proposal_count > 0:
                            logger.debug(f"🌤️ [防抖重置] 气候波动已平息，维持 {self.current_regime}")
                        self._proposed_regime = None
                        self._proposal_count = 0
                else:
                    needed = set(self.macro_symbols) - set(self.latest_features.keys())
                    logger.debug(f"⏳ 等待宏观基准对齐... 尚缺: {needed}")
                        
            except Exception as e:
                logger.error(f"💥 宏观心跳扫描崩溃: {e}", exc_info=True)
                
            # 🌟 核心修复 3：冷启动期间 1秒极速轮询，一旦接好历史数据瞬间秒切！
            sleep_time = self.check_interval if getattr(self, '_is_initialized', False) else 1.0
            await asyncio.sleep(sleep_time)
            
    def _execute_transition(self, new_regime: str, evaluator_name: str):
        """执行物理跃迁并全域广播"""
        old_regime = self.current_regime
        self.current_regime = new_regime
        
        vix_val = self.latest_features.get("US.^VIX", {}).get("current_price", 0.0)
        spy_features = self.latest_features.get("US.SPY", {})
        spy_trd = spy_features.get("Trend_Status", "UNKNOWN")
        
        # 构造强力的理由字符串，直接喂给 AI 探员，减少其工具调用
        rationale = (
            f"VIX水位: {vix_val:.2f} | SPY趋势: {spy_trd} | "
            f"MA20: {spy_features.get('MA20')} | "
            f"判定源: {evaluator_name} (已通过防抖校验)"
        )
        
        logger.warning(
            f"🔔 [宏观跃迁] 气候改变: {old_regime} ➔ 【{new_regime}】!\n"
            f"   └─ 依据: {rationale}"
        )
        
        self.event_bus.publish(MacroRegimeChangeEvent(
            timestamp=self.context.now_ts,
            source_plugin=self.plugin_id,
            old_regime=old_regime,
            new_regime=new_regime,
            vix_level=vix_val,
            spy_trend=spy_trd,
            rationale=rationale
        ))