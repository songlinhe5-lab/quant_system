# src/plugins/portfolio/mem_portfolio.py
import logging
from plugins.portfolio.fee_models import FeeEngine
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
        # 🌟 挂载计费引擎
        self.fee_engine = FeeEngine()

    async def startup(self) -> None:
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info(f"💼 内存账本已启动，初始资金: ${self.initial_cash:,.2f}")

    async def shutdown(self) -> None:
        self._print_status()

    async def on_tick(self, event: TickEvent) -> None:
        self.current_prices[event.entity.symbol] = event.entity.price

    async def on_fill(self, event: FillEvent) -> None:
        # trade_value = event.filled_price * event.filled_quantity
        symbol = event.symbol
        qty = event.filled_quantity
        price = event.filled_price
        action = event.action
        
        # 1. 启动计费引擎，获取精确损耗
        gross_value = price * qty
        fee_result = self.fee_engine.compute(symbol, price, qty, action.name)
        
        # 2. 执行物理账本加减法
        old_cash = self.cash
        net_cash_flow = 0.0
        
        # 初始化该股票持仓
        if event.symbol not in self.positions:
            self.positions[event.symbol] = 0

        # 处理买卖资金和持仓扣减
        if event.action == ActionType.BUY:
            # 买入：钱变少，股票变多。需要支付总额 + 手续费
            net_cash_flow = -(gross_value + fee_result.total_fee)
            self.cash += net_cash_flow
            self.positions[symbol] = self.positions.get(symbol, 0) + qty
            action_color = "🟢 BUY "
        else: # SELL
            # 卖出：钱变多，股票变少。拿到手的钱是总额 - 手续费
            net_cash_flow = gross_value - fee_result.total_fee
            self.cash += net_cash_flow
            self.positions[symbol] = self.positions.get(symbol, 0) - qty
            if self.positions[symbol] <= 0:
                del self.positions[symbol] # 清理空仓
            action_color = "🔴 SELL"
            
        # 3. 打印极客风【单笔交易结算单】
        breakdown_str = " | ".join([f"{k} ${v:.2f}" for k, v in fee_result.breakdown.items()])
        fee_rate = (fee_result.total_fee / gross_value) * 100 if gross_value > 0 else 0
        
        logger.info(
            f"🧾 [ 结算核心 ] 交易凭证解析完成 ──▶ 标的: {symbol} | 动作: {action_color}\n"
            f"   ├─ 成交摘要: {qty} 股 @ {price:.3f} (总额: ${gross_value:,.2f})\n"
            f"   ├─ 摩擦成本: {breakdown_str}\n"
            f"   ├─ 综合损耗: ${fee_result.total_fee:.2f} (实际费率: {fee_rate:.3f}%)\n"
            f"   └─ 资金池位: ${old_cash:,.2f} ──▶ ${self.cash:,.2f} (净流动: ${net_cash_flow:+,.2f})"
        )
        
        # logger.info(f"💰 [账本更新] {action_str} {event.filled_quantity}股 {event.symbol} | 现金变动: ${self.cash:,.2f} | 当前持仓: {self.positions[event.symbol]}")
        # self._print_status()

    def _print_status(self):
        # 👈 实时计算真实总资产！
        market_value = sum(qty * self.current_prices.get(sym, 0) for sym, qty in self.positions.items())
        total_equity = self.cash + market_value
        logger.info(f"📊 [账户透视] 总净值: ${total_equity:,.2f} | 现金: ${self.cash:,.2f} | 持仓市值: ${market_value:,.2f}")