import logging
import asyncio
import time
from typing import Dict, Any, List, Optional
from dataclasses import dataclass

from src.core.component import BaseComponent
from src.plugins.domain_events import AgentWakeUpEvent, TaskScheduleRequestEvent

logger = logging.getLogger("TaskScheduler")

@dataclass
class SuspendedTask:
    """挂起任务的数据结构 (长期记忆胶囊)"""
    task_id: str
    agent_name: str
    symbol: str
    wake_up_timestamp: float      # 计划唤醒的 Unix 时间戳
    context_data: Dict[str, Any]  # 探员睡觉前留下的线索/上下文

class TaskScheduler(BaseComponent):
    """
    时空调度引擎 (State & Cron Manager)
    负责探员状态的持久化、倒计时与精准唤醒。
    """
    plugin_id = "TaskScheduler"

    def on_init(self) -> None:
        # 内存任务池。后续可升级为存入 SQLite 以防系统重启丢失。
        self._pending_tasks: List[SuspendedTask] = []
        self._running = False
        self._monitor_task = None

    async def startup(self):
        self._running = True
        # 🌟 核心补齐：监听总线上的挂起请求
        self.event_bus.subscribe(TaskScheduleRequestEvent, self.on_schedule_request)
        logger.info("⏳ 时空调度引擎 (Task Scheduler) 已启动，准备接管长期追踪任务。")
        if not self._monitor_task or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._cron_loop())

    async def shutdown(self):
        self.event_bus.unsubscribe(TaskScheduleRequestEvent, self.on_schedule_request)
        self._running = False
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        logger.info("⏳ 时空调度引擎安全静默。")
        
    # 🌟 核心补齐：处理总线事件，转化为内部休眠胶囊
    async def on_schedule_request(self, event: TaskScheduleRequestEvent):
        """接收业务组件发来的定闹钟请求"""
        self.schedule_task(
            agent_name=event.agent_name,
            symbol=event.symbol,
            wake_up_delay_seconds=event.delay_seconds,
            context_data=event.context_data
        )

    def schedule_task(self, agent_name: str, symbol: str, wake_up_delay_seconds: float, context_data: Optional[Dict[str, Any]] = None):
        """
        挂起一个探员，约定在 N 秒后唤醒。
        """
        task_id = f"TASK_{agent_name}_{symbol}_{int(time.time())}"
        target_time = self.context.now_ts + wake_up_delay_seconds
        
        task = SuspendedTask(
            task_id=task_id,
            agent_name=agent_name,
            symbol=symbol,
            wake_up_timestamp=target_time,
            context_data=context_data or {}
        )
        self._pending_tasks.append(task)
        
        hours, remainder = divmod(wake_up_delay_seconds, 3600)
        minutes, _ = divmod(remainder, 60)
        logger.info(f"🛌 [休眠舱] 探员 {agent_name} ({symbol}) 已挂起。预计 {int(hours)}小时 {int(minutes)}分钟 后唤醒。")
        return task_id

    async def _cron_loop(self):
        """心跳轮询：扫描所有休眠舱，到点的立刻弹出唤醒事件"""
        while self._running:
            try:
                current_time = self.context.now_ts
                tasks_to_wake = []
                tasks_to_keep = []

                # 分离到点任务和未到点任务
                for task in self._pending_tasks:
                    if current_time >= task.wake_up_timestamp:
                        tasks_to_wake.append(task)
                    else:
                        tasks_to_keep.append(task)

                self._pending_tasks = tasks_to_keep

                # 发射唤醒事件
                for task in tasks_to_wake:
                    logger.warning(f"⏰ [闹钟触发] 正在唤醒探员: {task.agent_name} | 标的: {task.symbol}")
                    event = AgentWakeUpEvent(
                        timestamp=current_time,
                        source_plugin=self.plugin_id,
                        agent_name=task.agent_name,
                        symbol=task.symbol,
                        task_id=task.task_id,
                        context_data=task.context_data
                    )
                    self.event_bus.publish(event)

            except Exception as e:
                logger.error(f"时空调度引擎扫描异常: {e}", exc_info=True)
                
            # 每 10 秒扫描一次时空舱
            await asyncio.sleep(10.0)