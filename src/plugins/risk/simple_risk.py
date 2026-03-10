import time
import logging
from typing import Dict, List
from src.core.component import BaseComponent
from src.core.event_bus import EventBus
from src.core.models import SignalEvent, OrderEvent, FillEvent, TickEvent, AccountSyncEvent, PortfolioSnapshotEvent, ActionType

logger = logging.getLogger("simple_risk")

class SimpleRisk(BaseComponent):
    """高阶风控防火墙 (多重装甲门版)"""
    def on_init(self) -> None:
        self.config = self.context.config.get("plugin_configs", {}).get("SimpleRisk", {})
        
        # 1. 影子状态机 (Shadow State)
        self.positions: Dict[str, int] = {}
        self.current_prices: Dict[str, float] = {}
        self.total_assets: float = 1000000.0  # 初始假设，会被 Sync 覆盖
        self.peak_assets: float = 1000000.0   # 历史最高资产，用于算回撤
        
        # 2. 频率锁状态记录：symbol -> list of timestamps
        self.order_history: Dict[str, List[float]] = {}
        
        # 3. 风控阈值配置 (可抽离到 config.yaml)
        self.MAX_DRAWDOWN_LIMIT = 0.05        # 最大允许回撤 5%
        self.MAX_CONCENTRATION = 0.30         # 单一标的最高仓位 30%
        self.COOLDOWN_WINDOW_SEC = 60.0       # 冷却时间 60 秒
        self.MAX_ORDERS_PER_WINDOW = 1        # 冷却时间内最多发 1 单

    async def startup(self):
        # 订阅各种维度的事件，维持上帝视角
        self.event_bus.subscribe(SignalEvent, self.on_signal)
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        logger.info("🛡️ 高阶风控防火墙已启动 (已加载: 高频锁/回撤锁/仓位锁/裸空锁)。")

    async def shutdown(self):
        logger.info("🛡️ 风控防火墙已安全关闭。")

    # ==========================================
    # 状态同步区：维持风控视角的绝对正确
    # ==========================================
    async def on_tick(self, event: TickEvent):
        self.current_prices[event.entity.symbol] = event.entity.price

    async def on_account_sync(self, event: AccountSyncEvent):
        self.positions = event.positions.copy()
        self.total_assets = event.total_assets
        self.peak_assets = max(self.peak_assets, self.total_assets)
        
    async def on_snapshot(self, event: PortfolioSnapshotEvent):
        self.total_assets = event.total_assets
        self.peak_assets = max(self.peak_assets, self.total_assets)

    async def on_fill(self, event: FillEvent):
        symbol = event.symbol
        if event.action == ActionType.BUY:
            self.positions[symbol] = self.positions.get(symbol, 0) + event.filled_quantity
        elif event.action == ActionType.SELL:
            self.positions[symbol] = self.positions.get(symbol, 0) - event.filled_quantity
            if self.positions[symbol] <= 0:
                del self.positions[symbol]

    # ==========================================
    # 核心拦截区：漏斗式责任链
    # ==========================================
    async def on_signal(self, event: SignalEvent):
        symbol = event.symbol
        action = event.action
        
        # 假设风控默认每次允许交易 100 股，这里可以后续接入专门的 OrderSizer
        proposed_qty = 100 
        
        # --- 🛡️ 锁 1：防高频机枪锁 ---
        now = time.time()
        timestamps = self.order_history.get(symbol, [])
        # 清理过期的记录
        timestamps = [t for t in timestamps if now - t <= self.COOLDOWN_WINDOW_SEC]
        self.order_history[symbol] = timestamps
        
        if len(timestamps) >= self.MAX_ORDERS_PER_WINDOW:
            logger.warning(f"🛡️ [ 风控拦截 - 高频锁 ] 目标 {symbol} 在 {self.COOLDOWN_WINDOW_SEC}s 内发单已达上限，熔断执行！")
            return

        # --- 🛡️ 锁 2：单日最大回撤锁 ---
        if action == ActionType.BUY:
            current_drawdown = (self.peak_assets - self.total_assets) / self.peak_assets
            if current_drawdown >= self.MAX_DRAWDOWN_LIMIT:
                logger.warning(f"🛡️ [ 风控拦截 - 止损锁 ] 账户回撤已达 {current_drawdown*100:.2f}% (红线: {self.MAX_DRAWDOWN_LIMIT*100:.2f}%)，禁止开新仓！")
                return

        # --- 🛡️ 锁 3：极值仓位集中度锁 ---
        if action == ActionType.BUY:
            current_price = self.current_prices.get(symbol, 0)
            if current_price > 0 and self.total_assets > 0:
                current_qty = self.positions.get(symbol, 0)
                future_value = (current_qty + proposed_qty) * current_price
                concentration = future_value / self.total_assets
                
                if concentration > self.MAX_CONCENTRATION:
                    logger.warning(f"🛡️ [ 风控拦截 - 仓位锁 ] 买入后 {symbol} 集中度将达 {concentration*100:.1f}%，超限 ({self.MAX_CONCENTRATION*100:.1f}%)！")
                    return

        # --- 🛡️ 锁 4：裸卖空逻辑锁 ---
        if action == ActionType.SELL:
            current_pos = self.positions.get(symbol, 0)
            if current_pos < proposed_qty:
                logger.warning(f"🛡️ [ 风控拦截 - 协议终止 ] 违反 <禁止裸卖空> 法则。目标 {symbol} 仅有 {current_pos} 股，无法卖出！")
                return

        # ==========================================
        # 全部穿透，放行订单
        # ==========================================
        # 记录这次的发单时间
        self.order_history[symbol].append(now)
        
        order = OrderEvent(
            timestamp=self.context.now_ts,
            signal_id=event.event_id if event.event_id is not None else "",  # 👈 补上这个关键的血缘追踪 ID，让订单认祖归宗！
            source_plugin="SimpleRisk",
            symbol=event.symbol,
            action=event.action,
            quantity=event.suggested_quantity,
            price=event.price,  # 👈 接力传递给券商！
        )
        self.event_bus.publish(order)
        logger.info(f"🛡️ [ 防火墙穿透 ] 目标 {symbol} 四重核验合法。{action.name} {proposed_qty} 股指令已授权下发。")