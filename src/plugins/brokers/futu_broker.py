import logging
import asyncio
import threading
from typing import Dict
from futu import OpenUSTradeContext, OrderStatus, TrdEnv, TrdSide, OrderType, RET_OK, TradeOrderHandlerBase, ModifyOrderOp
import time

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import OrderEvent, FillEvent, OrderState, TickEvent
from src.core.ports import IBroker

logger = logging.getLogger("futu_broker")

# ==========================================
# 【新增部分 1】全局字典与回调监听类
# 放在 futu_broker.py 的顶部（import 语句下方）
# ==========================================

# 专门用于存放已提交但未成交的订单：{order_id: timestamp}
PENDING_ORDERS = {}

class OrderFeedbackHandler(TradeOrderHandlerBase):
    def on_recv_rsp(self, rsp_pb):
        ret_code, data = super(OrderFeedbackHandler, self).on_recv_rsp(rsp_pb)
        if ret_code == RET_OK:
            order_id = data['order_id'][0]
            status = data['order_status'][0]
            
            # 如果订单全部成交
            if status == OrderStatus.FILLED_ALL:
                print(f"✅ [富途] 订单 {order_id} 已全部成交！")
                if order_id in PENDING_ORDERS:
                    del PENDING_ORDERS[order_id]
                    # 未来扩展：在这里可以通知你的 mem_portfolio 更新真实余额
                    
            # 如果订单被撤销或提交失败
            elif status in [OrderStatus.CANCELLED_ALL, OrderStatus.CANCELLED_PART, OrderStatus.SUBMIT_FAILED]:
                print(f"🚫 [富途] 订单 {order_id} 已终止 (状态: {status})。")
                if order_id in PENDING_ORDERS:
                    del PENDING_ORDERS[order_id]
                    
        return RET_OK, data

class FutuBroker(IBroker):
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        # 富途 OpenD 的默认配置 (指向你 VPS 上运行的 OpenD 端口)
        self.host = '127.0.0.1'
        self.port = 11111
        
        # 🛡️ 核心安全配置：强制使用富途的模拟盘环境，防止误触实盘资金
        self.trd_env = TrdEnv.SIMULATE 
        
        self.trd_ctx = None
        self.latest_prices: Dict[str, float] = {}

    async def startup(self) -> None:
        """生命周期钩子：连接富途网关"""
        # 1. 初始化美股交易上下文
        self.trd_ctx = OpenUSTradeContext(host=self.host, port=self.port)
        # 监听器挂载到底层上下文中
        self.order_handler = OrderFeedbackHandler()
        self.trd_ctx.set_handler(self.order_handler)
        # 新增：启动一个独立的后台守护线程，专门用来查超时
        self._start_timeout_monitor()
        
        # 2. 挂载总线监听
        self.event_bus.subscribe(TickEvent, self.on_tick)
        async def submit_order_wrapper(order: OrderEvent):
            await self.submit_order(order)
        self.event_bus.subscribe(OrderEvent, submit_order_wrapper)
        
        logger.info(f"🏦 富途券商网关已连接 -> {self.host}:{self.port} | 交易环境: {'模拟盘' if self.trd_env == TrdEnv.SIMULATE else '实盘'}")

    async def shutdown(self) -> None:
        if self.trd_ctx:
            self.trd_ctx.close()
        logger.info("🏦 富途券商网关已安全断开。")

    async def on_tick(self, event: TickEvent) -> None:
        """维持最新报价字典，用于构造限价单"""
        self.latest_prices[event.entity.symbol] = event.entity.price

    async def submit_order(self, order: OrderEvent) -> bool:
        """核心逻辑：桥接异步总线与同步 SDK"""
        if self.context.is_halted():
            return False
        
        if self.trd_ctx is None:
            logger.error("❌ 富途交易上下文未初始化，无法提交订单！")
            return False

        price = self.latest_prices.get(order.symbol)
        if not price:
            logger.error(f"❌ 缺少 {order.symbol} 最新市价，无法向富途下单。")
            return False

        # 1. 转换系统标准模型为富途特定枚举
        futu_symbol = f"US.{order.symbol}"
        futu_side = TrdSide.BUY if order.action.name == "BUY" else TrdSide.SELL
        
        logger.info(f"📤 [富途] 准备发送订单: {futu_side} {order.quantity}股 {futu_symbol} @ {price:.2f}")

        # 2. 异步线程池隔离：防止富途 SDK 阻塞主事件循环
        ret, data = await asyncio.to_thread(
            self.trd_ctx.place_order,
            price=price,
            qty=order.quantity,
            code=futu_symbol,
            trd_side=futu_side,
            order_type=OrderType.NORMAL, # 使用普通限价单
            trd_env=self.trd_env
        )

        # 3. 处理富途返回结果
        if ret == RET_OK:
            futu_order_id = data['order_id'][0] # type: ignore
            PENDING_ORDERS[futu_order_id] = time.time()
            logger.info(f"✅ [富途] 真实订单 {futu_order_id} 提交成功，等待交易所撮合...")
            
            # (简化的成交假定) 真实生产中应监听富途的 OrderUpdate 状态推送，这里我们假定下单即成交
            # fill_event = FillEvent(
            #     event_id=f"FILL_{order.event_id}",
            #     source_plugin="FutuBroker",
            #     order_id=order.event_id,
            #     symbol=order.symbol,
            #     action=order.action,
            #     filled_quantity=order.quantity,
            #     filled_price=price,
            #     commission=2.00 # 估算 2 美元手续费
            # )
            # self.event_bus.publish(fill_event)
            # PENDING_ORDERS 是我们之前在文件顶部定义的全局字典
            PENDING_ORDERS[futu_order_id] = {
                'timestamp': time.time(),
                'origin_event_id': order.event_id,
                'symbol': order.symbol,
                'action': order.action
            }           
            return True
        else:
            logger.error(f"❌ [富途] 下单失败: {data}")
            return False
        
    # 👇 新增：添加一个专门查超时的工具方法
    def check_timeouts(self, timeout_seconds=60):
        if self.trd_ctx is None:
            return
        current_time = time.time()
        # 注意：这里必须用 list() 包裹，防止在遍历字典时发生字典大小改变而报错
        for oid, start_time in list(PENDING_ORDERS.items()):
            if current_time - start_time > timeout_seconds:
                print(f"⏳ [富途] 订单 {oid} 挂单超过 {timeout_seconds} 秒未成交，执行自动撤单！")
                # 向富途发送撤单指令
                self.trd_ctx.modify_order(ModifyOrderOp.CANCEL, oid, 0, 0)
                # 撤单指令发出后，不用在这里 del PENDING_ORDERS[oid]。
                # 因为撤单成功后，富途会推送 CANCELLED_ALL 状态给上面的 OrderFeedbackHandler，在那里会自动清理。
                
    # 👇 新增：后台监控线程的具体实现
    def _start_timeout_monitor(self):
        def monitor_loop():
            print("👁️ [富途] 订单超时监控线程已启动...")
            while True:
                time.sleep(5)  # 每 5 秒钟醒来检查一次
                self.check_timeouts(timeout_seconds=60)
                
        # daemon=True 意味着主程序退出时，这个线程也会自动干净地退出
        monitor_thread = threading.Thread(target=monitor_loop, daemon=True)
        monitor_thread.start()