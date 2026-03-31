import logging
import asyncio
import random
import time
from typing import Dict, Any

from src.core.component import BaseComponent
# 🌟 统一使用系统标准定义的 OrderRequestEvent
from src.plugins.domain_events import OrderRequestEvent

logger = logging.getLogger("AlgoEngine")

class AlgoExecutionEngine(BaseComponent):
    """
    🧊 智能拆单与算法交易引擎 (TWAP 冰山混淆进化版)
    职责：
    1. 拦截带有 algo_name 的母单 (Parent Order)，将其切分为隐蔽的子单 (Child Orders)。
    2. 严格遵守交易所 Lot Size (手数) 限制，注入随机微扰 (Jitter) 对抗 HFT。
    3. 🌟 优化：增强了任务生命周期管理与进度追踪元数据，并修复了极端条件陷阱。
    """
    plugin_id = "AlgoExecutionEngine"

    def on_init(self) -> None:
        # 活跃任务记录：TaskID -> asyncio.Task
        self.active_algos: Dict[str, asyncio.Task] = {}
        self.running = False

    async def startup(self) -> None:
        self.running = True
        # 订阅全局订单请求总线
        self.event_bus.subscribe(OrderRequestEvent, self.on_order_request)
        logger.info("🧊 智能拆单与算法交易引擎 (AlgoExecutionEngine) 已点火就绪！")

    async def shutdown(self) -> None:
        self.running = False
        self.event_bus.unsubscribe(OrderRequestEvent, self.on_order_request)
        # 优雅关机：取消所有仍在执行的冰山切片任务
        for task_id, task in list(self.active_algos.items()):
            if not task.done():
                task.cancel()
        logger.info("🧊 冰山算法引擎已安全静默。")

    async def on_order_request(self, event: OrderRequestEvent):
        if not self.running:
            return
            
        # 1. 过滤：忽略普通单 (NONE) 和已经是切片产物的子单 (防止死循环)
        algo_name = getattr(event, 'algo_name', 'NONE')
        if not algo_name or algo_name.upper() == "NONE" or getattr(event, 'parent_order_id', ""):
            return
            
        # 2. 拦截并执行 TWAP 母单
        if algo_name.upper() == "TWAP":
            # 生成唯一的内部追踪 ID
            task_id = f"TWAP_{event.symbol}_{int(time.time())}_{random.randint(1000, 9999)}"
            task = asyncio.create_task(self._execute_twap_iceberg(event, task_id))
            self.active_algos[task_id] = task

    async def _execute_twap_iceberg(self, parent: OrderRequestEvent, task_id: str):
        """
        🌊 核心冰山执行逻辑：结合 LotSize 对齐、随机时间微扰与异常清理
        """
        # 使用 try...finally 确保任务 ID 最终一定会被清理
        try:
            # 🌟 强制转换为 float，满足数学计算类型安全
            total_qty = float(parent.quantity)
            symbol = str(parent.symbol)
            
            # 🌟 优化1：防范非法数量输入导致死循环或除零错误
            if total_qty <= 0:
                logger.error(f"❌ [TWAP 拒绝] 母单 {symbol} 数量非法 ({total_qty})，直接丢弃。")
                return
                
            # 🌟 强转为 int，切断 Pylance 对 getattr 的 Any/float 推断恐惧
            algo_dur = int(getattr(parent, 'algo_duration', 1800))
            if algo_dur <= 0: 
                algo_dur = 1800
                
            logger.warning(f"⏳ [TWAP 启动] 母单拦截: {symbol} | 总量 {total_qty} | 隐藏时长: {algo_dur}s")
            
            # 3. 手数约束与对齐 (Lot Size Alignment)
            # 默认：美股 1 股一手，港股 100 股一手
            lot_size = self.context.lot_sizes.get(symbol, 1 if symbol.startswith("US.") else 100)
            
            # 4. 降级逻辑：总量过小 (不足 3 手) 不拆单
            if total_qty < lot_size * 3:
                logger.warning(f"⚠️ [TWAP 降级] {symbol} 总量({total_qty})过小，无法有效切割，退化为直接发单。")
                self._emit_child_order(parent, total_qty, 1, 1)
                return

            # 5. 智能切片密度计算
            # 每 3 分钟发一刀，最少 3 刀，最多 30 刀 (增强大额订单的切片密度)
            slices = int(min(30, max(3, algo_dur // 180)))
            
            # 计算每笔碎单的基础股数，并按 LotSize 向下取整
            base_qty_per_slice = (total_qty // slices) // lot_size * lot_size
            
            # 极端保护：如果单笔太小，则强制为一手，并重算切片数
            if base_qty_per_slice == 0:
                base_qty_per_slice = lot_size
                slices = int(total_qty // lot_size)

            remaining_qty = total_qty
            base_interval = algo_dur / slices

            logger.info(f"🔪 [TWAP 切分] 计划分 {slices} 次发射 | 平均间隔 {base_interval:.1f}s | 每笔约 {base_qty_per_slice} 股")

            # 6. 核心执行循环
            for i in range(slices):
                if not self.running or remaining_qty <= 0:
                    break
                
                # 最后一刀包尾，或者剩下的不足 1.5 倍基础量时直接全发
                current_slice_qty = base_qty_per_slice
                if i == slices - 1 or remaining_qty < base_qty_per_slice * 1.5:
                    current_slice_qty = remaining_qty
                
                # 🌟 发射子单 (传入类型如今绝对安全：float, float, int, int)
                self._emit_child_order(parent, current_slice_qty, i + 1, slices)
                
                remaining_qty -= current_slice_qty
                if remaining_qty <= 0:
                    break
                    
                # 7. 反侦察时间微扰 (Jitter)
                # 注入 0.8 ~ 1.2 倍的随机抖动，破坏固定频率，防止被高频盯盘
                jitter_factor = random.uniform(0.8, 1.2)
                await asyncio.sleep(base_interval * jitter_factor)

            logger.info(f"✅ [TWAP 完美收官] {symbol} 母单执行完毕，实际累计成交意图: {total_qty - remaining_qty} 股")

        except asyncio.CancelledError:
            logger.warning(f"🛑 [TWAP 终止] {symbol} 异步任务被强行取消，剩余 {remaining_qty} 股未发。")
        except Exception as e:
            logger.error(f"❌ [TWAP 崩溃] {symbol} 算法执行严重异常: {e}", exc_info=True)
        finally:
            # 无论如何，一定要清理活跃任务映射表，防止内存泄漏
            self.active_algos.pop(task_id, None)

    def _emit_child_order(self, parent: OrderRequestEvent, qty: float, idx: int, total: int):
        """
        物理克隆：将母单转化为纯净的 Broker 可执行子单
        """
        # 🌟 优化2：安全提取并合并母单元数据，确保 AI 策略来源等审计字段不丢失
        parent_meta = getattr(parent, 'metadata', None)
        child_meta = parent_meta.copy() if isinstance(parent_meta, dict) else {}
        
        child_meta.update({
            "is_algo_child": True,
            "slice_index": idx,
            "total_slices": total,
            "algo_type": "TWAP"
        })

        child = OrderRequestEvent(
            timestamp=self.context.now_ts,
            source_plugin=self.plugin_id,
            symbol=parent.symbol,
            action=parent.action,
            target_weight=getattr(parent, 'target_weight', 0.0),
            confidence=getattr(parent, 'confidence', 0.0),
            current_price=getattr(parent, 'current_price', 0.0),
            source_signal_id=getattr(parent, 'source_signal_id', None),
            quantity=qty,
            # 子单通常使用市价 MARKET 以保证切片即时成交
            order_type=parent.order_type,
            limit_price=getattr(parent, 'limit_price', None),
            rationale=f"TWAP Iceberg Slice {idx}/{total} - {getattr(parent, 'rationale', '')}"
        )          
        
        # 🌟 动态属性附加：挂载用于系统追踪与路由的非强结构字段
        child.algo_name = "NONE" # 清除标记，确保底层 Broker 无条件放行
        child.parent_order_id = str(getattr(parent, 'event_id', f"P_{int(time.time())}"))
        child.metadata = child_meta
                
        self.event_bus.publish(child)
        logger.debug(f"💧 [TWAP 冰山发单] {parent.symbol} 子单 {idx}/{total} | 数量: {qty}")