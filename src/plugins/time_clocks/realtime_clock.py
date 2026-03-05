import logging
import asyncio
from datetime import datetime
from src.core.context import SystemContext
from src.core.event_bus import EventBus

logger = logging.getLogger("realtime_clock")

class RealtimeClock:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context

    @property
    def now(self) -> datetime:
        """[架构宪法] 统一时间访问接口"""
        return datetime.now()
    
    async def sleep(self, seconds: float):
        await asyncio.sleep(seconds)

    async def startup(self) -> None:
        logger.info("⏰ RealtimeClock 启动成功。")

    async def shutdown(self) -> None:
        pass