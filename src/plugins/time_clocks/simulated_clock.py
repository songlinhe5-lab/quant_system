import logging
import asyncio
from datetime import datetime
from src.core.context import SystemContext
from src.core.event_bus import EventBus

logger = logging.getLogger("simulated_clock")

class SimulatedClock:
    def __init__(self, event_bus: EventBus, context: SystemContext, start_time: str = "2000-01-01 00:00:00", **kwargs):
        self.event_bus = event_bus
        self.context = context
        # 初始化一个默认历史起点 (1970年或任意时间)，稍后会被 CSVProvider 真实数据的时间戳覆盖
        self._current_time = datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S")
        logger.info(f"⏳ 虚拟时钟已初始化，起点: {self._current_time}")

    @property
    def now(self) -> datetime:
        """[架构宪法] 统一时间访问接口 (返回内部被拨动的历史假时间)"""
        return self._current_time

    def set_time(self, new_time: datetime):
        """[核心魔法] 允许外部数据源 (如 CSVProvider) 强行拨动时间指针"""
        self._current_time = new_time

    async def sleep(self, seconds: float):
        """
        [性能引擎] 回测模式下无视设定的休眠时间 (如 15 秒)。
        使用 asyncio.sleep(0) 仅仅为了出让当前协程的执行权，
        防止事件循环卡死，从而实现“零等待”的极速回测！
        """
        await asyncio.sleep(0)

    async def startup(self) -> None:
        logger.info("⏳ SimulatedClock 启动成功，系统已进入【时光机回测模式】。")

    async def shutdown(self) -> None:
        pass