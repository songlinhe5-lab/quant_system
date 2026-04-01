import asyncio
import logging
import time
from typing import Dict, Any, List, Set
from src.core.component import BaseComponent
from src.plugins.portfolio.fee_models import FeeEngine
# 注意：业务事件从 domain_events 导入，核心事件从 models 导入
from src.core.models import (
    AccountSyncEvent, FillEvent, OrderEvent, OrderState, OrderUpdateEvent, TickEvent, 
    ActionType, PositionSyncEvent
)
from src.plugins.domain_events import SubscribeRequestEvent

logger = logging.getLogger("MemoryPortfolio")

class MemoryPortfolio(BaseComponent):
    """
    资管中心与状态网关 (MemoryPortfolio v4.0 - 多账户硬隔离版)
    职责:
    1. 维护全系统唯一鲜活的内存账本 (L1 状态机)，严格按 account_id 进行二维物理隔离。
    2. 彻底杜绝跨账户对账导致的“持仓误杀”与“幽灵账号”残留。
    3. 响应业务组件(如 AIAgentStrategy) 的索取请求，提供零延迟状态对齐与全局聚合。
    4. 引入资金/持仓冻结机制，在发单瞬间锁定额度，彻底防御超买超卖。
    5. 追踪订单微观状态机 (OrderUpdateEvent)，安全解冻被拒/撤单资金。
    6. 支持长效限价单/止损单的精确释放：记录原始委托价，防范滑点与低价成交造成的资金永久锁死。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("MemoryPortfolio", {})
        
        # 🟢 核心内存状态 (🌟 核心重构：全部升维为 account_id 隔离的二维字典)
        self.accounts: Dict[str, Dict[str, Any]] = {}                 # {acc_id: account_data}
        self.positions_by_acc: Dict[str, Dict[str, float]] = {}       # {acc_id: {symbol: qty}}
        self.current_prices: Dict[str, float] = {}                    # 全局行情缓存 (标的价格共享)
                
        # 🔒 冻结账本：用于控制挂单途中的物理敞口
        self.frozen_positions_by_acc: Dict[str, Dict[str, float]] = {} # {acc_id: {symbol: qty}}
        
        # 🌟 订单委托价缓存：用于精准解冻限价单资金
        self.order_price_cache: Dict[str, float] = {}   # {local_order_id: original_price}
        
        self.fee_engine = FeeEngine()
        
        # 🌟 幽灵猎杀清单：按账户隔离的『死亡宣告』名单
        self.closed_symbols_by_acc: Dict[str, Set[str]] = {}          # {acc_id: set(symbols)}

    async def startup(self) -> None:
        # 🌟 依赖倒置核心：主动将自己暴露给上下文的抽象槽位
        self.context.portfolio = self
        
        # 1. 订阅券商/网关层发出的绝对真理（用于对齐内存）
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.subscribe(PositionSyncEvent, self.on_position_sync)
        
        # 2. 订阅成交回报（用于实时增量计算内存）
        self.event_bus.subscribe(FillEvent, self.on_fill)
        
        # 3. 订阅行情（用于实时折算市值）
        self.event_bus.subscribe(TickEvent, self.on_tick)
        
        # 4. 🌟 核心：响应业务层的拉取请求 (The RPC Responder)
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        
        logger.info("💼 资管状态网关启动 | 启用多账户物理隔离与微观冻结锁。")

    async def shutdown(self) -> None:
        self.event_bus.unsubscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.unsubscribe(PositionSyncEvent, self.on_position_sync)
        self.event_bus.unsubscribe(FillEvent, self.on_fill)
        self.event_bus.unsubscribe(TickEvent, self.on_tick)
        self.event_bus.unsubscribe(SubscribeRequestEvent, self.on_subscribe_request)
        if self.context.portfolio is self:
            self.context.portfolio = None
        logger.info("💼 资管状态网关安全下线。")
        
    # ==========================================
    # 🦆 鸭子类型实现：全局聚合透传层 (向下游策略提供无感知的聚合数据)
    # ==========================================
    @property
    def global_positions(self) -> Dict[str, float]:
        """获取全域标的持仓聚合字典"""
        agg_pos = {}
        for acc_pos in self.positions_by_acc.values():
            for sym, qty in acc_pos.items():
                agg_pos[sym] = agg_pos.get(sym, 0.0) + qty
        return agg_pos
        
    @property
    def global_total_assets(self) -> float:
        """获取全域总资产"""
        return sum(float(acc.get("total_assets", acc.get("cash", 0.0))) for acc in self.accounts.values())

    @property
    def global_buying_power(self) -> float:
        """🌟 全局真实购买力 = 所有账户的 (可用现金 - 挂单冻结现金)"""
        bp = 0.0
        for acc in self.accounts.values():
            cash = float(acc.get("cash", 0.0))
            frozen = float(acc.get("frozen_cash", 0.0))
            bp += max(0.0, cash - frozen)
        return bp

    def get_global_symbol_qty(self, symbol: str) -> float:
        """🌟 真实可卖数量 = (多账户总持仓) - (多账户挂单冻结持仓)"""
        total_qty = 0.0
        frozen_qty = 0.0
        for acc_pos in self.positions_by_acc.values():
            total_qty += acc_pos.get(symbol, 0.0)
        for acc_froz in self.frozen_positions_by_acc.values():
            frozen_qty += acc_froz.get(symbol, 0.0)
        return max(0.0, total_qty - frozen_qty)
    
    # ==========================================
    # 🔒 订单生命周期管理：冻结、解冻与清算
    # ==========================================
    def _get_event_account(self, event: Any) -> str:
        """安全提取事件绑定的 account_id，找不到则拿内存里第一个，或用 DEFAULT_ACC"""
        acc_id = getattr(event, 'account_id', getattr(event, 'acc_id', None))
        if not acc_id:
            acc_id = list(self.accounts.keys())[0] if self.accounts else "DEFAULT_ACC"
        return str(acc_id)

    async def on_order_submitted(self, event: OrderEvent):
        if getattr(event, 'algo_name', 'NONE') != "NONE":
            logger.info(f"🧊 [算法母单过滤] 跳过冰山算法 {event.event_id} 全额冻结，交由子单锁资。")
            return
            
        acc_id = self._get_event_account(event)
        symbol, qty, price = event.symbol, event.quantity, event.price
        
        # 初始化账户字典防止 KeyError
        self.accounts.setdefault(acc_id, {})
        self.frozen_positions_by_acc.setdefault(acc_id, {})
        
        if event.event_id:
            self.order_price_cache[event.event_id] = price
        
        if event.action == ActionType.BUY:
            frozen_amount = qty * price
            self.accounts[acc_id]["frozen_cash"] = self.accounts[acc_id].get("frozen_cash", 0.0) + frozen_amount
            logger.info(f"🔒 [资产冻结] {acc_id} 发射 {symbol} 买单，抢占冻结资金: ${frozen_amount:,.2f}")
        else:
            self.frozen_positions_by_acc[acc_id][symbol] = self.frozen_positions_by_acc[acc_id].get(symbol, 0) + qty
            logger.info(f"🔒 [资产冻结] {acc_id} 发射 {symbol} 卖单，抢占冻结持仓: {qty} 股")

    async def on_order_update(self, event: OrderUpdateEvent):
        acc_id = self._get_event_account(event)
        
        if event.state in [OrderState.CANCELLED, OrderState.REJECTED, OrderState.FAILED, OrderState.FILLED]:
            self.order_price_cache.pop(event.order_id, None)
            
        if event.state in [OrderState.CANCELLED, OrderState.REJECTED, OrderState.FAILED]:
            unfilled_qty = event.total_quantity - event.filled_quantity
            if unfilled_qty > 0:
                if event.action == ActionType.BUY:
                    unfrozen_amount = unfilled_qty * event.order_price
                    if acc_id in self.accounts:
                        current_frozen = self.accounts[acc_id].get("frozen_cash", 0.0)
                        self.accounts[acc_id]["frozen_cash"] = max(0.0, current_frozen - unfrozen_amount)
                        logger.warning(f"🔓 [资产解冻] {acc_id} 订单 {event.state.name} | 释放 {event.symbol} 资金: ${unfrozen_amount:,.2f}")
                else:
                    if acc_id in self.frozen_positions_by_acc:
                        current_frozen = self.frozen_positions_by_acc[acc_id].get(event.symbol, 0)
                        self.frozen_positions_by_acc[acc_id][event.symbol] = max(0, current_frozen - unfilled_qty)
                        logger.warning(f"🔓 [资产解冻] {acc_id} 订单 {event.state.name} | 释放 {event.symbol} 持仓: {unfilled_qty} 股")

    # ==========================================
    # 📡 业务交互层：响应 AI 大脑或风控的索取请求
    # ==========================================
    async def on_subscribe_request(self, event: SubscribeRequestEvent):
        """当业务组件需要对齐数据时，分发所有账户的当前状态快照"""
        if "SYNC_ALL_POSITIONS" in event.symbols:
            logger.info("📡 [状态分发] 收到索取请求，正在按账户独立广播内存快照...")
            
            for acc_id, acc_pos in self.positions_by_acc.items():
                pos_list = [{"symbol": sym, "qty": qty} for sym, qty in acc_pos.items() if qty > 0]
                
                # 🌟 死亡宣告投递：带上 qty=0 逼迫下游（如 DataRecorder）删库
                closed_set = self.closed_symbols_by_acc.get(acc_id, set())
                for sym in closed_set:
                    if sym not in acc_pos:
                        pos_list.append({"symbol": sym, "qty": 0.0})
                
                sync_event = PositionSyncEvent(
                    timestamp=self.context.now_ts,
                    account_id=acc_id,
                    positions=pos_list,
                    source_plugin="MemoryPortfolio"
                )
                self.event_bus.publish(sync_event)

    # ==========================================
    # 📥 状态更新层：监听总线事件维护 L1 缓存
    # ==========================================
    async def on_account_sync(self, event: AccountSyncEvent):
        """接收底层的绝对资金真理，按 account_id 严格隔离校准"""
        acc_id = str(event.account_data.get("account_id", event.account_data.get("acc_id", "DEFAULT_ACC")))
        
        # 🌟 避免冲掉我们在盘中努力维护的 frozen_cash
        current_frozen = 0.0
        if acc_id in self.accounts:
            current_frozen = self.accounts[acc_id].get("frozen_cash", 0.0)
            
        self.accounts[acc_id] = event.account_data
        if "frozen_cash" not in self.accounts[acc_id]:
            self.accounts[acc_id]["frozen_cash"] = current_frozen
            
        logger.info(f"🏦 [内存同步] 账户资金已对齐: {acc_id}")

    async def on_position_sync(self, event: PositionSyncEvent):
        """接收底层的绝对持仓真理，执行标记-清除 (Mark & Sweep) 算法隔离清洗"""
        if event.source_plugin == "MemoryPortfolio":
            return
            
        acc_id = str(getattr(event, 'account_id', 'DEFAULT_ACC'))
        self.positions_by_acc.setdefault(acc_id, {})
        self.closed_symbols_by_acc.setdefault(acc_id, set())
            
        new_positions = {}
        for pos in event.positions:
            sym = pos.get("symbol")
            qty = pos.get("qty", 0)
            if qty > 0:
                new_positions[sym] = qty
                
        # 🌟 Mark & Sweep 幽灵猎杀：比对的是「当前账户」的老底仓与新底仓
        old_symbols = set(self.positions_by_acc[acc_id].keys())
        new_symbols = set(new_positions.keys())
        dead_symbols = old_symbols - new_symbols
        
        if dead_symbols:
            logger.warning(f"🧹 [内存清洗] 账户 [{acc_id}] 端已无 {dead_symbols} 持仓，已列入该账户的『死亡宣告』！")
            for sym in dead_symbols:
                self.closed_symbols_by_acc[acc_id].add(sym)
                
        self.positions_by_acc[acc_id].clear()
        self.positions_by_acc[acc_id].update(new_positions)
        logger.info(f"🎯 [内存同步] 账户 [{acc_id}] 底仓对齐完成: {list(self.positions_by_acc[acc_id].keys())}")

    async def on_fill(self, event: FillEvent):
        """内存物理增量结算"""
        acc_id = self._get_event_account(event)
        self.accounts.setdefault(acc_id, {})
        self.positions_by_acc.setdefault(acc_id, {})
        self.frozen_positions_by_acc.setdefault(acc_id, {})
        self.closed_symbols_by_acc.setdefault(acc_id, set())
        
        symbol, qty, price, action = event.symbol, event.filled_quantity, event.filled_price, event.action
        
        fee_result = self.fee_engine.compute(symbol, price, qty, action.name)
        event.commission = fee_result.total_fee 
        
        gross_value = price * qty
        original_order_price = self.order_price_cache.get(event.order_id, price)
        frozen_to_release = original_order_price * qty
        
        if action == ActionType.BUY:
            net_flow = gross_value + fee_result.total_fee
            self.accounts[acc_id]["cash"] = self.accounts[acc_id].get("cash", 0.0) - net_flow
            
            current_frozen = self.accounts[acc_id].get("frozen_cash", 0.0)
            self.accounts[acc_id]["frozen_cash"] = max(0.0, current_frozen - frozen_to_release)
            
            self.positions_by_acc[acc_id][symbol] = self.positions_by_acc[acc_id].get(symbol, 0) + qty
        else: # SELL
            net_flow = gross_value - fee_result.total_fee
            self.positions_by_acc[acc_id][symbol] = self.positions_by_acc[acc_id].get(symbol, 0) - qty
            
            self.frozen_positions_by_acc[acc_id][symbol] = max(0, self.frozen_positions_by_acc[acc_id].get(symbol, 0) - qty)
            self.accounts[acc_id]["cash"] = self.accounts[acc_id].get("cash", 0.0) + net_flow
            
            # 如果平仓完毕，加入死亡名单以广播删库
            if self.positions_by_acc[acc_id][symbol] <= 0: 
                self.positions_by_acc[acc_id].pop(symbol, None)
                self.closed_symbols_by_acc[acc_id].add(symbol) 
                
        logger.debug(f"🧾 [内存增量更新] {acc_id} - {symbol} {action.name} 成交，现金变动: {net_flow:,.2f}")

    async def on_tick(self, event: TickEvent):
        self.current_prices[event.entity.symbol] = event.entity.price