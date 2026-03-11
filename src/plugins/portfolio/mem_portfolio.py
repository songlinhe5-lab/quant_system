# src/plugins/portfolio/mem_portfolio.py
import asyncio
from datetime import datetime
import logging
import time
from typing import Dict
from src.core.component import BaseComponent
from src.plugins.portfolio.fee_models import FeeEngine
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import AccountSyncEvent, FillEvent, PortfolioSnapshotEvent, TickEvent, ActionType

logger = logging.getLogger("mem_portfolio")

class MemoryPortfolio(BaseComponent):
    def on_init(self) -> None:
        # 从配置读取，默认 100万 初始资金
        config = self.context.config.get("plugin_configs", {}).get("MemoryPortfolio", {})
        self.initial_cash = config.get("initial_cash", 1_000_000.0)
        self.snapshot_interval = config.get("snapshot_interval", 60.0)
        
        self.initial_cash = self.context.config.get("initial_cash", 1000000.0)
        self.cash = self.initial_cash
        self.positions: Dict[str, int] = {}      # 股票持仓
        self.current_prices: Dict[str, float] = {} # 最新行情缓存
        self.fee_engine = FeeEngine()
        self._snapshot_task = None
        self.hk_assets = 0.0
        self.us_assets = 0.0
        
        # 🌟 增加这一行，订阅券商的真实账本同步事件
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)

    async def startup(self) -> None:
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self._snapshot_task = asyncio.create_task(self._snapshot_loop())
        logger.info(f"💼 内存账本已启动 | 初始资金: ${self.initial_cash:,.2f} | 快照频率: {self.snapshot_interval}s")

    async def shutdown(self) -> None:
        logger.info("💼 内存账本准备下线...")
        
        # 🌟 核心修复：死前大喊一声，确保最后一刻的资产状态被绝对定格
        await self._broadcast_snapshot(is_immediate=True)
        
        if self._snapshot_task:
            self._snapshot_task.cancel()
        self._print_status() # 退出前打印最后状态
        logger.info("💼 内存账本已保存并关闭。")

    async def on_account_sync(self, event: AccountSyncEvent):
        """接收富途券商的真实账本，强制覆盖本地沙盒数据！"""
        self.cash = event.cash
        self.positions = event.positions 
        
        # 修正：通过动态方法计算总资产，避免覆盖类属性
        current_assets = self.get_total_assets()
        self.hk_assets = getattr(event, 'hk_assets', 0.0)
        self.us_assets = getattr(event, 'us_assets', 0.0)
        logger.info(f"💼 [账本强制对齐] 内存账本已接管真实账户数据 | 总资产: HK${current_assets:,.2f} | 美元: ${self.us_assets:,.2f} | 港币: HK${self.hk_assets:,.2f} | 持仓位标的: {list(self.positions.keys())}")
        
    def get_positions_value(self) -> float:
        """【核心】实时计算当前总持仓市值"""
        return sum(qty * self.current_prices.get(sym, 0.0) for sym, qty in self.positions.items())

    def get_total_assets(self) -> float:
        """【核心】实时计算当前账户总权益"""
        return self.cash + self.get_positions_value()

    async def on_tick(self, event: TickEvent) -> None:
        self.current_prices[event.entity.symbol] = event.entity.price

    async def on_fill(self, event: FillEvent) -> None:
        symbol, qty, price, action = event.symbol, event.filled_quantity, event.filled_price, event.action
        
        # 1. 计费
        gross_value = price * qty
        fee_result = self.fee_engine.compute(symbol, price, qty, action.name)
        event.commission = fee_result.total_fee # 注入 commission 供 DataRecorder 使用
        
        # 2. 物理结算
        old_cash = self.cash
        if action == ActionType.BUY:
            net_flow = -(gross_value + fee_result.total_fee)
            self.positions[symbol] = self.positions.get(symbol, 0) + qty
        else: # SELL
            net_flow = gross_value - fee_result.total_fee
            self.positions[symbol] = self.positions.get(symbol, 0) - qty
            if self.positions[symbol] <= 0: del self.positions[symbol]

        self.cash += net_flow
        
        # 3. 🌟 核心日志：带有 order_id 的平账核销证明
        logger.info(
            f"🧾 [ 结算核心 ] 发票核销完成 ──▶ 关联订单: {event.order_id}\n"
            f"   ├─ 标的动作: {symbol} | {action.name} {qty} 股\n"
            f"   ├─ 资金变动: ${old_cash:,.2f} ──▶ ${self.cash:,.2f}\n"
            f"   └─ 摩擦损耗: ${fee_result.total_fee:.2f}"
        )
        
        # 💡 4. 成交后立刻强制广播一次快照，确保数据录入数据库
        await self._broadcast_snapshot(is_immediate=True)

    async def _snapshot_loop(self):
        """周期性心跳快照"""
        while True:
            await asyncio.sleep(self.snapshot_interval)
            await self._broadcast_snapshot()

    async def _broadcast_snapshot(self, is_immediate=False):
        p_val = self.get_positions_value()
        t_assets = self.cash + p_val
        snapshot = PortfolioSnapshotEvent(
            source_plugin="MemoryPortfolio",
            timestamp=self.context.now_ts,
            total_assets=t_assets,
            cash=self.cash,
            positions_value=p_val,
            positions=self.positions.copy(),  # 🌟 核心新增：让快照事件携带持仓字典！
            hk_assets=self.hk_assets,
            us_assets=self.us_assets
        )
        self.event_bus.publish(snapshot)
        if is_immediate:
            logger.debug(f"📸 [ 实时快照 ] 交易触发净值存盘: ${t_assets:,.2f}")

    def _print_status(self):
        logger.info(f"📊 [账户透视] 总净值: ${self.get_total_assets():,.2f} | 现金: ${self.cash:,.2f} | 美元: ${self.us_assets:,.2f} | 港币: HK${self.hk_assets:,.2f}")