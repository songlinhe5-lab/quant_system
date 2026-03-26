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
    资管中心与状态网关 (MemoryPortfolio v3.0)
    职责:
    1. 维护全系统唯一鲜活的内存账本 (L1 状态机)。
    2. 彻底剥离数据库读写逻辑（存储逻辑已转移至 DataRecorder 旁路监听）。
    3. 响应业务组件(如 AIAgentStrategy) 的索取请求，提供零延迟状态对齐。
    4. 引入资金/持仓冻结机制，在发单瞬间锁定额度，彻底防御超买超卖。
    5. 追踪订单微观状态机 (OrderUpdateEvent)，安全解冻被拒/撤单资金。
    6. 支持长效限价单/止损单的精确释放：记录原始委托价，防范滑点与低价成交造成的资金永久锁死。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("MemoryPortfolio", {})
        
        # 🟢 核心内存状态
        self.account_data: Dict[str, Any] = {}          # 包含 cash, total_assets 等
        self.positions: Dict[str, float] = {}             # 持仓字典 {symbol: qty}
        self.current_prices: Dict[str, float] = {}      # 最新成交价缓存
                
        # 🔒 冻结账本：用于控制挂单途中的物理敞口
        self.frozen_positions: Dict[str, float] = {}      # 挂出卖单但尚未成交的股票数
        
        # 🌟 订单委托价缓存：用于精准解冻限价单资金
        self.order_price_cache: Dict[str, float] = {}   # {local_order_id: original_price}
        
        self.fee_engine = FeeEngine()
        
        # 🌟 幽灵猎杀清单：记录已经被彻底平仓的标的，等待向下游进行“死亡宣告”
        self.closed_symbols: Set[str] = set()

    async def startup(self) -> None:
        # 🌟 依赖倒置核心：主动将自己暴露给上下文的抽象槽位
        # 即使这里因为毫秒级时序错位挂载晚了，AI 那边的 _get_portfolio 也会通过鸭子类型主动把它嗅探出来！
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
        
        logger.info("💼 资管状态网关启动 | 启用订单微观状态机与硬核资金冻结锁。")

    async def shutdown(self) -> None:
        
        # 1. 订阅券商/网关层发出的绝对真理（用于对齐内存）
        self.event_bus.unsubscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.unsubscribe(PositionSyncEvent, self.on_position_sync)
        
        # 2. 订阅成交回报（用于实时增量计算内存）
        self.event_bus.unsubscribe(FillEvent, self.on_fill)
        
        # 3. 订阅行情（用于实时折算市值）
        self.event_bus.unsubscribe(TickEvent, self.on_tick)
        
        # 4. 🌟 核心：响应业务层的拉取请求 (The RPC Responder)
        self.event_bus.unsubscribe(SubscribeRequestEvent, self.on_subscribe_request)
        if self.context.portfolio is self:
            self.context.portfolio = None
        logger.info("💼 资管状态网关安全下线。")
        
    # ==========================================
    # 🦆 鸭子类型实现：严格遵循 IPortfolioService 协议
    # 只要有了下面这些属性，系统里的任何探员都能“闻”出它是资管网关！
    # ==========================================
    @property
    def global_positions(self) -> Dict[str, float]:
        """获取全域标的持仓聚合字典"""
        return self.positions
        
    @property
    def global_total_assets(self) -> float:
        """获取全域总资产"""
        # 富途接口返回的一般包含 total_assets，如果是其他模拟数据可用 cash 兜底
        return float(self.account_data.get("total_assets", self.account_data.get("cash", 0.0)))

    @property
    def global_buying_power(self) -> float:
        """🌟 真实购买力 = 可用现金 - 挂单冻结现金"""
        cash = float(self.account_data.get("cash", 0.0))
        frozen = float(self.account_data.get("frozen_cash", 0.0))
        return max(0.0, cash - frozen)

    def get_global_symbol_qty(self, symbol: str) -> float:
        """🌟 真实可卖数量 = 总持仓 - 挂单冻结持仓"""
        total_qty = self.positions.get(symbol, 0)
        frozen_qty = self.frozen_positions.get(symbol, 0)
        return max(0, total_qty - frozen_qty)
    
    # ==========================================
    # 🔒 订单生命周期管理：冻结、解冻与清算
    # ==========================================
    async def on_order_submitted(self, event: OrderEvent):
        """
        [意图拦截] 风控通过并发单的瞬间，立刻在内存里冻结额度，防止后续 Tick 触发重复发单。
        """
        # 🌟 算法母单仅为拆单意图，不进行全额物理冻结 (采用子单 JIT 实时物理冻结策略)
        if getattr(event, 'algo_name', 'NONE') != "NONE":
            logger.info(f"🧊 [算法母单过滤] 侦测到冰山算法意图 {event.event_id}，跳过全额资金冻结，交由切片子单实施 JIT 锁资。")
            return
        symbol, qty, price = event.symbol, event.quantity, event.price
        
        # 🌟 记忆委托时的申报价格，防范后续低价成交导致解冻不全
        if event.event_id:
            self.order_price_cache[event.event_id] = price
        
        if event.action == ActionType.BUY:
            frozen_amount = qty * price
            self.account_data["frozen_cash"] = self.account_data.get("frozen_cash", 0.0) + frozen_amount
            logger.info(f"🔒 [资产冻结] 发射 {symbol} 买单，抢占冻结资金: ${frozen_amount:,.2f}")
        else:
            self.frozen_positions[symbol] = self.frozen_positions.get(symbol, 0) + qty
            logger.info(f"🔒 [资产冻结] 发射 {symbol} 卖单，抢占冻结持仓: {qty} 股")

    async def on_order_update(self, event: OrderUpdateEvent):
        """
        [状态追溯] 当底层券商反馈订单被撤销、拒绝或失败时，释放未成交部分的冻结额度。
        """
        # 🌟 无论是失败还是彻底成交，到达终态时清理价格缓存，防止内存泄漏
        if event.state in [OrderState.CANCELLED, OrderState.REJECTED, OrderState.FAILED, OrderState.FILLED]:
            self.order_price_cache.pop(event.order_id, None)
            
        if event.state in [OrderState.CANCELLED, OrderState.REJECTED, OrderState.FAILED]:
            unfilled_qty = event.total_quantity - event.filled_quantity
            if unfilled_qty > 0:
                if event.action == ActionType.BUY:
                    unfrozen_amount = unfilled_qty * event.order_price
                    current_frozen = self.account_data.get("frozen_cash", 0.0)
                    self.account_data["frozen_cash"] = max(0.0, current_frozen - unfrozen_amount)
                    logger.warning(f"🔓 [资产解冻] 订单 {event.state.name} | 释放 {event.symbol} 资金: ${unfrozen_amount:,.2f}")
                else:
                    current_frozen = self.frozen_positions.get(event.symbol, 0)
                    self.frozen_positions[event.symbol] = max(0, current_frozen - unfilled_qty)
                    logger.warning(f"🔓 [资产解冻] 订单 {event.state.name} | 释放 {event.symbol} 持仓: {unfilled_qty} 股")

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
            
            # 2. 🌟 致命一击：把被平仓的标的带上 qty=0 硬塞进广播列表，逼迫下游删库！
            for sym in self.closed_symbols:
                if sym not in self.positions:
                    pos_list.append({"symbol": sym, "qty": 0.0})
            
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
        # 🌟 避免冲掉我们在盘中努力维护的 frozen_cash
        current_frozen = self.account_data.get("frozen_cash", 0.0)
        self.account_data = event.account_data
        if "frozen_cash" not in self.account_data:
            self.account_data["frozen_cash"] = current_frozen
            
        logger.info(f"🏦 [内存同步] 账户资金已对齐: {self.account_data.get('account_id')}")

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
                
        # 🌟 寻找幽灵：看看有哪些老标的，在券商发来的新列表里消失了
        for old_sym in list(self.positions.keys()):
            if old_sym not in new_positions:
                self.closed_symbols.add(old_sym)
                logger.warning(f"🧹 [内存清洗] 券商端已无 {old_sym} 持仓，已列入『死亡宣告』广播名单！")
                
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
        
        # 🌟 核心修复：获取该单下单时的原始委托价，如果找不到则以本次成交价兜底
        original_order_price = self.order_price_cache.get(event.order_id, price)
        frozen_to_release = original_order_price * qty
        
        if action == ActionType.BUY:
            net_flow = gross_value + fee_result.total_fee
            # 扣除真实的可用现金
            self.account_data["cash"] = self.account_data.get("cash", 0.0) - net_flow
            
            # 🌟 精准解冻：以原始委托价解冻，完美处理限价单以更低价格成交的“差额滑点”问题
            current_frozen = self.account_data.get("frozen_cash", 0.0)
            self.account_data["frozen_cash"] = max(0.0, current_frozen - frozen_to_release)
            
            # 正式划拨头寸
            self.positions[symbol] = self.positions.get(symbol, 0) + qty
        else: # SELL
            net_flow = gross_value - fee_result.total_fee
            # 真实持仓减少
            self.positions[symbol] = self.positions.get(symbol, 0) - qty
            # 解除占用的预冻结头寸
            self.frozen_positions[symbol] = max(0, self.frozen_positions.get(symbol, 0) - qty)
            self.account_data["cash"] = self.account_data.get("cash", 0.0) + net_flow
            
            if self.positions[symbol] <= 0: 
                self.positions.pop(symbol, None)
                # 🌟 加入幽灵名单，下次同步时就会发送 qty=0 广播杀掉它！
                self.closed_symbols.add(symbol) 
                
        logger.debug(f"🧾 [内存增量更新] {symbol} {action.name} 成交，现金变动: {net_flow:,.2f}")

    async def on_tick(self, event: TickEvent):
        """更新价格缓存，用于后续扩展的市值折算"""
        self.current_prices[event.entity.symbol] = event.entity.price
        