"""
系统核心事件总线 (Core Event Bus)
基于 asyncio 的发布-订阅 (Pub/Sub) 机制。全系统模块解耦的通信大动脉。
"""
import asyncio
import logging
from typing import Type, Callable, Dict, List, Any, Awaitable
from collections import defaultdict

from .models import BaseEvent, EmergencyHaltEvent

logger = logging.getLogger(__name__)

# 定义处理器类型注解：接收一个事件，返回一个协程 (Coroutine)
EventHandler = Callable[[Any], Awaitable[None]]

class EventBus:
    """
    核心异步事件总线。
    支持非阻塞的事件分发，确保高耗时任务（如 AI 推理、网络请求）不会卡死主交易循环。
    """
    def __init__(self):
        # 路由表：事件类型 -> 订阅该事件的异步处理器列表
        self._subscribers: Dict[Type[BaseEvent], List[EventHandler]] = defaultdict(list)
        
        # 关键防御机制：保持对后台 Task 的强引用，防止运行中的任务被 Python 的垃圾回收器意外杀掉
        self._background_tasks = set()
        
    def subscribe(self, event_type: Type[BaseEvent], handler: EventHandler) -> None:
        """
        订阅事件。
        :param event_type: models.py 中定义的事件类 (如 SignalEvent)
        :param handler: 异步回调函数 (async def ...)
        """
        if handler not in self._subscribers[event_type]:
            self._subscribers[event_type].append(handler)
            logger.info(f"🔗 [EventBus] 订阅注册成功: {handler.__name__} -> {event_type.__name__}")

    def publish(self, event: BaseEvent) -> None:
        """
        发布事件 (非阻塞触发，Fire-and-Forget)。
        """
        event_type = type(event)
        handlers = self._subscribers.get(event_type, [])
        
        if not handlers:
            logger.debug(f"⚠️ [EventBus] 事件丢弃 (无订阅者): {event_type.__name__}")
            return
            
        for handler in handlers:
            # 将异步处理器包装为一个 Task，推入 asyncio 事件循环后台执行
            task = asyncio.create_task(self._safe_execute(handler, event))
            
            # 加入强引用集合
            self._background_tasks.add(task)
            # 任务完成后，自动从强引用集合中移除，释放内存
            task.add_done_callback(self._background_tasks.discard)

    async def _safe_execute(self, handler: EventHandler, event: BaseEvent) -> None:
        """
        沙盒执行器：隔离单一插件崩溃对全系统的影响。
        """
        try:
            # 真正执行插件逻辑的地方
            await handler(event)
        except Exception as e:
            # 绝对防线：捕获所有异常。绝不能因为一个旁路日志插件崩了，导致主交易循环停止
            logger.error(
                f"❌ [EventBus] 插件执行异常! Handler: {handler.__name__}, Event: {type(event).__name__}\n"
                f"错误详情: {str(e)}", 
                exc_info=True
            )
            
            # 如果是极其严重的内核级错误，可以直接在这里拉响物理熔断警报
            # self.publish(EmergencyHaltEvent(reason=f"Handler {handler.__name__} crashed: {str(e)}"))