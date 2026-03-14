import logging
import asyncio
import random
from typing import Dict
from src.core.component import BaseComponent
from src.core.models import OrderEvent

logger = logging.getLogger("AlgoEngine")

class AlgoExecutionEngine(BaseComponent):
    """
    🧊 智能拆单与算法交易引擎 (TWAP / VWAP 冰山引擎)
    职责：
    拦截带有 algo_name 的母单 (Parent Order)，将其切分为若干个隐蔽的子单 (Child Orders)。
    并通过时间微扰 (Jitter) 分批发射，防止大单砸盘和高频做市商 (HFT) 的猎杀。
    """
    plugin_id = "AlgoExecutionEngine"

    def on_init(self) -> None:
        self.active_algos: Dict[str, asyncio.Task] = {}
        self.running = False

    async def startup(self) -> None:
        self.running = True
        self.event_bus.subscribe(OrderEvent, self.on_order_event)
        logger.info("🧊 智能拆单与算法交易引擎 (AlgoExecutionEngine) 已点火就绪！")

    async def shutdown(self) -> None:
        self.running = False
        for task in self.active_algos.values():
            if not task.done():
                task.cancel()
        logger.info("🧊 冰山算法引擎已安全静默。")

    async def on_order_event(self, event: OrderEvent):
        # 1. 忽略普通单和已经是切片产物的子单
        if getattr(event, 'algo_name', 'NONE') == "NONE" or getattr(event, 'parent_order_id', ""):
            return
            
        # 2. 拦截并执行算法母单
        if event.algo_name is not None and event.algo_name.upper() == "TWAP":
            task = asyncio.create_task(self._execute_twap(event))
            # 🌟 修复 Pylance 警告：安全转换为 str 保证字典 Key 类型安全
            if event.event_id:
                self.active_algos[str(event.event_id)] = task

    async def _execute_twap(self, parent: OrderEvent):
        algo_dur = getattr(parent, 'algo_duration', 1800)
        if algo_dur <= 0: algo_dur = 1800 # 默认半小时隐蔽期
        
        logger.warning(f"⏳ [TWAP 启动] 母单 {parent.event_id} | {parent.action.name} {parent.symbol} | 总量 {parent.quantity} | 目标隐藏时长: {algo_dur}秒")
        
        lot_size = self.context.lot_sizes.get(parent.symbol, 1 if parent.symbol.startswith("US.") else 100)
        total_qty = parent.quantity
        
        if total_qty < lot_size * 3:
            logger.warning(f"⚠️ [TWAP 降级] 总量({total_qty})过小，无法进行有效切割，退化为市价一刀切。")
            self._emit_child(parent, total_qty, 1, 1)
            return

        # 智能切割：每 3-5 分钟发一刀，最多切 15 刀，最少 3 刀
        slices = min(15, max(3, algo_dur // 180)) 
        base_qty_per_slice = (total_qty // slices) // lot_size * lot_size
        
        if base_qty_per_slice == 0:
            base_qty_per_slice = lot_size
            slices = total_qty // lot_size

        remaining_qty = total_qty
        base_interval = algo_dur / slices

        for i in range(slices):
            if not self.running or remaining_qty <= 0: break
            
            # 最后一刀包尾，或者如果剩下的渣渣不够两刀，就一把梭哈
            current_qty = base_qty_per_slice
            if i == slices - 1 or remaining_qty < base_qty_per_slice * 1.5:
                current_qty = remaining_qty
            
            logger.info(f"🔪 [TWAP 幽灵切片 {i+1}/{slices}] 释放子单: {current_qty} 股 | 剩余待发: {remaining_qty - current_qty} 股")
            self._emit_child(parent, current_qty, i+1, slices)
            
            remaining_qty -= current_qty
            if remaining_qty <= 0: break
            
            # 🌟 高级反侦察：注入 0.7 ~ 1.3 倍的随机睡眠抖动，破坏固定频率规律，防止被高频资金(HFT)狙击
            jitter = random.uniform(0.7, 1.3)
            await asyncio.sleep(base_interval * jitter)
            
        logger.info(f"✅ [TWAP 结束] 算法母单 {parent.event_id} 已完美化整为零，全部潜入暗池。")
        # 🌟 修复 Pylance 警告：安全地强转为字符串，匹配 Dict[str, asyncio.Task]
        if parent.event_id:
            self.active_algos.pop(str(parent.event_id), None)

    def _emit_child(self, parent: OrderEvent, qty: int, slice_idx: int, total_slices: int):
        # 将母单克隆为纯净的物理子单
        child = OrderEvent(
            timestamp=self.context.now_ts,
            source_plugin=self.plugin_id,
            signal_id=getattr(parent, 'signal_id', ''),
            symbol=parent.symbol,
            action=parent.action,
            quantity=qty,
            price=parent.price,
            order_type=parent.order_type,
            algo_name="NONE",              # 🌟 恢复为普通单，欺骗 FutuBroker 认为这是一笔普通交易
            parent_order_id=str(parent.event_id) # 🌟 打上母单烙印
        )
        # 在 ID 里加上切片编号便于审计
        if child.event_id:
            child.event_id = f"{child.event_id}_SLICE_{slice_idx}"
            
        self.event_bus.publish(child)