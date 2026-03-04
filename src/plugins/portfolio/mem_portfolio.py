import logging
from typing import Dict
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import TickEvent, FillEvent

logger = logging.getLogger("mem_portfolio")

class MemoryPortfolio:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        # 初始本金设定为 10 万美元
        self.initial_cash = 100000.0
        self.cash = self.initial_cash
        
        # 记录持仓数量: symbol -> quantity
        self.positions: Dict[str, int] = {}
        # 记录最新价格: symbol -> price
        self.current_prices: Dict[str, float] = {}

    async def startup(self) -> None:
        """生命周期钩子：在系统启动时挂载监听器"""
        # 1. 订阅行情：用于实时盯市 (Mark-to-Market)，计算动态净值
        self.event_bus.subscribe(TickEvent, self.on_tick)
        
        # 2. 订阅成交回报：用于真实变动资金和股数
        self.event_bus.subscribe(FillEvent, self.on_fill)
        
        logger.info(f"💼 内存账本已启动，初始资金: ${self.initial_cash:,.2f}")

    async def shutdown(self) -> None:
        logger.info("💼 内存账本已安全保存并关闭。")

    async def on_tick(self, event: TickEvent) -> None:
        """事件处理：更新最新价"""
        entity = event.entity
        self.current_prices[entity.symbol] = entity.price
        
        # 为了控制台演示直观，我们只在 AAPL 数据到来时打印一次净值概览
        if entity.symbol == "AAPL":
            self._log_net_worth()

    async def on_fill(self, event: FillEvent) -> None:
        """事件处理：真实成交扣减资金"""
        cost = event.filled_price * event.filled_quantity + event.commission
        
        if event.action.name == "BUY":
            self.cash -= cost
            self.positions[event.symbol] = self.positions.get(event.symbol, 0) + event.filled_quantity
        elif event.action.name == "SELL":
            self.cash += cost
            self.positions[event.symbol] = self.positions.get(event.symbol, 0) - event.filled_quantity
            
        logger.info(f"💰 [账本更新] 成功 {event.action.name} {event.filled_quantity}股 {event.symbol}，剩余现金: ${self.cash:,.2f}")

    def _log_net_worth(self):
        """计算并打印账户当前总价值"""
        market_value = sum(self.positions.get(sym, 0) * price for sym, price in self.current_prices.items())
        total_equity = self.cash + market_value
        logger.info(f"📊 [账户透视] 总净值: ${total_equity:,.2f} | 现金: ${self.cash:,.2f} | 持仓市值: ${market_value:,.2f}")