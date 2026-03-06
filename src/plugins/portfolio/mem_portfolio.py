# src/plugins/portfolio/mem_portfolio.py
import logging
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import FillEvent, TickEvent, ActionType

logger = logging.getLogger("mem_portfolio")

class MemoryPortfolio:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        self.initial_cash = 1_000_000.0
        self.cash = self.initial_cash
        self.positions = {}      # 👈 持仓字典: {'AAPL': 100}
        self.current_prices = {} # 👈 最新价，用于计算市值

    async def startup(self) -> None:
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info(f"💼 内存账本已启动，初始资金: ${self.initial_cash:,.2f}")

    async def shutdown(self) -> None:
        self._print_status()

    async def on_tick(self, event: TickEvent) -> None:
        self.current_prices[event.entity.symbol] = event.entity.price

    async def on_fill(self, event: FillEvent) -> None:
        trade_value = event.filled_price * event.filled_quantity
        
        # 初始化该股票持仓
        if event.symbol not in self.positions:
            self.positions[event.symbol] = 0

        # 处理买卖资金和持仓扣减
        if event.action == ActionType.BUY:
            self.cash -= (trade_value + event.commission)
            self.positions[event.symbol] += event.filled_quantity
            action_str = "买入"
        else: # SELL
            self.cash += (trade_value - event.commission)
            self.positions[event.symbol] -= event.filled_quantity
            action_str = "卖出"
            
        logger.info(f"💰 [账本更新] {action_str} {event.filled_quantity}股 {event.symbol} | 现金变动: ${self.cash:,.2f} | 当前持仓: {self.positions[event.symbol]}")
        self._print_status()

    def _print_status(self):
        # 👈 实时计算真实总资产！
        market_value = sum(qty * self.current_prices.get(sym, 0) for sym, qty in self.positions.items())
        total_equity = self.cash + market_value
        logger.info(f"📊 [账户透视] 总净值: ${total_equity:,.2f} | 现金: ${self.cash:,.2f} | 持仓市值: ${market_value:,.2f}")