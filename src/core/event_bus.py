"""
系统核心事件总线 (Core Event Bus)
基于 asyncio 的发布-订阅 (Pub/Sub) 机制。全系统模块解耦的通信大动脉。
"""
import asyncio
import logging
from typing import Type, Callable, List, Dict, Any, TypeVar, Awaitable
from src.core.models import BaseEvent

logger = logging.getLogger("event_bus")

T = TypeVar("T", bound=BaseEvent)
# 定义订阅者回调类型：接收一个事件对象，返回 Awaitable
Handler = Callable[[Any], Awaitable[None]]

class EventBus:
    def __init__(self):
        # 存储事件类型及其对应的订阅者列表
        self._subscribers: Dict[Type[BaseEvent], List[Handler]] = {}
        # 强引用池，防止正在执行的任务被垃圾回收 (GC) 意外终止
        self._active_tasks = set()
        
        try:
            self.loop = asyncio.get_running_loop()
        except RuntimeError:
            self.loop = None
            logger.warning("⚠️ EventBus 初始化时未找到运行中的事件循环。")
            
    async def stop(self):
        """停止所有正在处理的任务"""
        for task in self._active_tasks:
            task.cancel()
        self._active_tasks.clear()


    def subscribe(self, event_type: Type[T], handler: Handler):
        """订阅特定类型的事件"""
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        if handler not in self._subscribers[event_type]:
            self._subscribers[event_type].append(handler)
            logger.debug(f"📌 {handler.__qualname__} 已成功订阅事件: {event_type.__name__}")
            
    def unsubscribe(self, event_type: Type[Any], handler: Any):
        """取消订阅"""
        if event_type in self._subscribers and handler in self._subscribers[event_type]:
            self._subscribers[event_type].remove(handler)
            logger.debug(f"✂️ {handler.__qualname__} 已取消订阅事件: {event_type.__name__}")
            
    def publish(self, event: BaseEvent):
        """发布事件 (非阻塞)"""
        event_type = type(event)
        handlers = self._subscribers.get(event_type, [])
        
        if not handlers:
            return

        for handler in handlers:
            # 为每个订阅者创建一个独立的异步任务
            task = asyncio.create_task(self._safe_handle(handler, event))
            self._active_tasks.add(task)
            # 任务完成后从强引用池中移除
            task.add_done_callback(self._active_tasks.discard)

    # 🌟 补全 3：跨线程安全发布通道
    def publish_threadsafe(self, event: Any):
        """
        跨线程安全发布事件。
        如果当前在底层的 C++ 回调线程或画图子线程中，必须调用此方法！
        """
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.publish, event)
        else:
            logger.error(f"🚨 跨线程投递失败：事件循环未就绪或已关闭！丢弃事件: {type(event).__name__}")
            
    async def _safe_handle(self, handler: Handler, event: BaseEvent):
        """沙盒执行：确保单个插件崩溃不会波及整个总线"""
        try:
            await handler(event)
        except Exception as e:
            logger.error(
                f"🚨 事件处理失败 | 插件: {handler.__qualname__} | "
                f"事件: {type(event).__name__} | 错误: {e}", 
                exc_info=True
            )

    async def wait_until_complete(self):
        """等待当前所有正在处理的事件完成 (常用于关机或测试)"""
        if self._active_tasks:
            await asyncio.gather(*self._active_tasks, return_exceptions=True)