import logging
from collections import deque
from typing import Dict
from datetime import datetime

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import TickEvent, SignalEvent, ActionType

logger = logging.getLogger("dual_ma_strategy")

class DualMAStrategy:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        # 策略参数：快线与慢线窗口
        self.short_window = 5
        self.long_window = 10
        
        # 状态机：记录每只股票的价格历史 (Symbol -> 滑动窗口)
        self.history: Dict[str, deque] = {}
        # 状态机：记录当前交易意图状态，防止重复发单 (Symbol -> 是否持有)
        self.is_holding: Dict[str, bool] = {}

    async def startup(self) -> None:
        """生命周期钩子：订阅行情数据"""
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info(f"🧠 双均线策略大脑已启动 (快线:{self.short_window}, 慢线:{self.long_window})")

    async def shutdown(self) -> None:
        logger.info("🧠 双均线策略大脑已休眠。")

    async def on_tick(self, event: TickEvent) -> None:
        """核心决策逻辑：每次价格跳动都会触发重新计算"""
        symbol = event.entity.symbol
        price = event.entity.price

        # 初始化滑动窗口和持仓状态
        if symbol not in self.history:
            # 使用 deque 设置最大长度，自动淘汰旧数据，性能极佳
            self.history[symbol] = deque(maxlen=self.long_window)
            self.is_holding[symbol] = False
            
        self.history[symbol].append(price)

        # 数据量不足以计算慢线时，处于“观察期”，直接跳过
        if len(self.history[symbol]) < self.long_window:
            return

        # 计算移动平均线
        prices = list(self.history[symbol])
        short_ma = sum(prices[-self.short_window:]) / self.short_window
        long_ma = sum(prices) / self.long_window

        # 决策逻辑：金叉与死叉
        signal = None
        
        # 金叉：短线上穿长线，且当前未持有 -> 产生买入意图
        if short_ma > long_ma and not self.is_holding[symbol]:
            logger.info(f"📈 [{symbol}] 捕捉到金叉 (快:{short_ma:.2f} > 慢:{long_ma:.2f}) -> 准备买入")
            signal = SignalEvent(
                event_id=f"SIG_BUY_{symbol}_{int(datetime.now().timestamp())}",
                source_plugin="DualMAStrategy",
                symbol=symbol,
                action=ActionType.BUY,
                suggested_quantity=100, # 每次建议买入 100 股
                rationale="Dual MA Golden Cross"
            )
            self.is_holding[symbol] = True # 更新内部状态，防止连续发出买单

        # 死叉：短线下穿长线，且当前持有 -> 产生卖出意图
        elif short_ma < long_ma and self.is_holding[symbol]:
            logger.info(f"📉 [{symbol}] 捕捉到死叉 (快:{short_ma:.2f} < 慢:{long_ma:.2f}) -> 准备卖出")
            signal = SignalEvent(
                event_id=f"SIG_SELL_{symbol}_{int(datetime.now().timestamp())}",
                source_plugin="DualMAStrategy",
                symbol=symbol,
                action=ActionType.SELL,
                suggested_quantity=100,
                rationale="Dual MA Death Cross"
            )
            self.is_holding[symbol] = False

        # 如果产生了信号，抛给总线，让风控 (Risk) 去审核
        if signal:
            self.event_bus.publish(signal)