import asyncio
import logging
import time
from typing import Dict, Any, List
from src.core.component import BaseComponent
from src.plugins.portfolio.fee_models import FeeEngine
from src.core.event_bus import EventBus
from src.core.context import SystemContext
# 注意：业务事件从 domain_events 导入，核心事件从 models 导入
from src.core.models import (
    AccountSyncEvent, FillEvent, PortfolioSnapshotEvent, TickEvent, 
    ActionType, PositionSyncEvent
)
from src.plugins.domain_events import SubscribeRequestEvent

logger = logging.getLogger("MemoryPortfolio")

class MemoryPortfolio(BaseComponent):
    """
    资管中心与状态网关 (MemoryPortfolio v3.0)
    职责:
    1. 维护全系统唯一鲜活的内存账本 (L1 状态机)。
    2. 彻底剥离数据库读写逻辑（存储逻辑已转移至 DataRecorder 旁路监听）。
    3. 响应业务组件(如 AIAgentStrategy) 的索取请求，提供零延迟状态对齐。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("MemoryPortfolio", {})
        
        # 🟢 核心内存状态
        self.account_data: Dict[str, Any] = {}          # 包含 cash, total_assets 等
        self.positions: Dict[str, int] = {}             # 持仓字典 {symbol: qty}
        self.current_prices: Dict[str, float] = {}      # 最新成交价缓存
        
        self.fee_engine = FeeEngine()

    async def startup(self) -> None:
        # 1. 订阅券商/网关层发出的绝对真理（用于对齐内存）
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.subscribe(PositionSyncEvent, self.on_position_sync)
        
        # 2. 订阅成交回报（用于实时增量计算内存）
        self.event_bus.subscribe(FillEvent, self.on_fill)
        
        # 3. 订阅行情（用于实时折算市值）
        self.event_bus.subscribe(TickEvent, self.on_tick)
        
        # 4. 🌟 核心：响应业务层的拉取请求 (The RPC Responder)
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        
        logger.info("💼 资管状态网关已启动 | 模式: 纯内存极速同步 | 数据库存储: 走总线旁路")

    async def shutdown(self) -> None:
        logger.info("💼 资管状态网关安全下线。")

    # ==========================================
    # 📡 业务交互层：响应 AI 大脑或风控的索取请求
    # ==========================================
    async def on_subscribe_request(self, event: SubscribeRequestEvent):
        """
        当业务组件需要对齐数据时，本组件作为内存源，将当前状态打包抛回总线。
        """
        if "SYNC_ALL_POSITIONS" in event.symbols:
            logger.info("📡 [状态分发] 收到业务层索取请求，正在广播当前内存持仓快照...")
            
            # 将内存字典转换为标准的 List[Dict] 传输格式
            pos_list = [
                {"symbol": sym, "qty": qty} 
                for sym, qty in self.positions.items() if qty > 0
            ]
            
            # 封装对齐事件并重新抛回总线
            sync_event = PositionSyncEvent(
                timestamp=self.context.now_ts,
                account_id=self.account_data.get("account_id", "DEFAULT_ACC"),
                positions=pos_list,
                source_plugin="MemoryPortfolio" # 标记来源，防止循环回流
            )
            self.event_bus.publish(sync_event)

    # ==========================================
    # 📥 状态更新层：监听总线事件维护 L1 缓存
    # ==========================================
    async def on_account_sync(self, event: AccountSyncEvent):
        """接收底层的绝对资金真理，校准内存"""
        self.account_data = event.account_data
        logger.debug(f"🏦 [内存同步] 账户资金已对齐: {self.account_data.get('account_id')}")

    async def on_position_sync(self, event: PositionSyncEvent):
        """接收底层的绝对持仓真理，校准内存"""
        # ⚠️ 屏蔽自己发出的“响应请求”广播，只处理来自 FutuBroker 等真实底层的对齐
        if event.source_plugin == "MemoryPortfolio":
            return
            
        new_positions = {}
        for pos in event.positions:
            sym = pos.get("symbol")
            qty = pos.get("qty", 0)
            if qty > 0:
                new_positions[sym] = qty
                
        self.positions.clear()
        self.positions.update(new_positions)
        logger.info(f"🎯 [内存同步] 底仓已与券商绝对真理对齐: {list(self.positions.keys())}")

    async def on_fill(self, event: FillEvent):
        """
        [增量更新] 订单成交后，立刻在内存里预演资金和持仓变化。
        这样业务组件在下一毫秒查询时，就能拿到由于成交导致的变化，无需等待数据库写入。
        """
        symbol, qty, price, action = event.symbol, event.filled_quantity, event.filled_price, event.action
        
        # 1. 模拟计费
        fee_result = self.fee_engine.compute(symbol, price, qty, action.name)
        # 顺手把估算的佣金回填到事件，供 DataRecorder 异步存储
        event.commission = fee_result.total_fee 
        
        # 2. 内存物理结算
        gross_value = price * qty
        current_cash = self.account_data.get("cash", 0.0)
        
        if action == ActionType.BUY:
            net_flow = -(gross_value + fee_result.total_fee)
            self.positions[symbol] = self.positions.get(symbol, 0) + qty
        else: # SELL
            net_flow = gross_value - fee_result.total_fee
            self.positions[symbol] = self.positions.get(symbol, 0) - qty
            if self.positions[symbol] <= 0: 
                self.positions.pop(symbol, None)

        self.account_data["cash"] = current_cash + net_flow
        logger.debug(f"🧾 [内存增量更新] {symbol} {action.name} 成交，现金变动: {net_flow:,.2f}")

    async def on_tick(self, event: TickEvent):
        """更新价格缓存，用于后续扩展的市值折算"""
        self.current_prices[event.entity.symbol] = event.entity.price