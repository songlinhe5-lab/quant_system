import logging
import asyncio
import time
from src.core.component import BaseComponent
from src.core.models import TickEvent
from src.plugins.domain_events import SystemTelemetryEvent

logger = logging.getLogger("SystemMonitor")

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False

class SystemMonitorEngine(BaseComponent):
    """
    系统健康与硬件遥测引擎 (System Monitor Engine)
    职责:
    1. 纯粹的 IT 运维监控，独立于所有金融交易逻辑。
    2. 定期轮询 CPU、RAM 负载。
    3. 监听 Tick 评估系统端到端 API 延迟。
    4. 评估 EventBus 队列拥堵情况，并广播 SystemTelemetryEvent。
    """
    plugin_id = "SystemMonitorEngine"

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("SystemMonitorEngine", {})
        self.poll_interval = config.get("poll_interval", 5.0)
        
        self.cpu_usage = 0.0
        self.ram_usage = 0.0
        self.latest_api_latency = 0.0
        
        self._running = False
        self._monitor_task = None

    async def startup(self) -> None:
        self._running = True
        
        # 监听 Tick 仅仅是为了计算网络往返延迟
        self.event_bus.subscribe(TickEvent, self._on_tick_for_latency)
        
        if not HAS_PSUTIL:
            logger.warning("⚠️ 未安装 psutil，系统硬件遥测将以 0.0 降级运行。建议执行: pip install psutil")
            
        logger.info("🖥️ MISSION CONTROL - 系统级硬件与网络遥测引擎已点火！")
        
        if not self._monitor_task or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._telemetry_loop())

    async def shutdown(self) -> None:
        self._running = False
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        logger.info("🖥️ 系统遥测引擎已安全静默。")

    async def _on_tick_for_latency(self, event: TickEvent):
        """计算底层 API 传输到总线的物理延迟 (Tick 级)"""
        
        # 🌟 核心拦截 1：只评估真正的流媒体实时源，彻底剔除 YFinance 等基于 K 线/轮询的源！
        # 轮询源的 timestamp 通常是 K 线起始时间，计算延迟毫无意义且会严重污染数据。
        if getattr(event.entity, 'engine', '') not in ["Finnhub", "FutuOpenD"]:
            return
            
        if event.entity.timestamp > 0:
            # 🌟 优化：event.timestamp 是本机网关刚接收到并实例化事件的时间 (比 now_ts 更早、更精确)
            # event.entity.timestamp 是交易所撮合发生时的物理时间
            delay = event.timestamp if event.timestamp is not None else 0 - event.entity.timestamp
            
            # 🌟 核心拦截 2：消除跨国机房的时钟漂移 (Clock Drift)
            # 如果本地服务器时钟比交易所慢，会出现负数延迟，直接视为极速 (0.0)，防止事件被错误丢弃！
            if delay < 0:
                delay = 0.0
                
            # 🌟 核心拦截 3：消除盘后滞后推送或断线重连后的数据洪峰
            # 正常的网络滑点通常在 0.001s ~ 1.5s 之间。如果大于 10 秒，
            # 说明这是断线重连后补发的大量历史 Tick，绝对不能用它来污染当前网络延迟的均线！
            if delay <= 10.0:
                # 简单指数平滑 (EMA)，防止极个别延迟尖刺造成系统恐慌
                self.latest_api_latency = (self.latest_api_latency * 0.8) + (delay * 0.2)

    async def _telemetry_loop(self):
        """核心监控循环：高频采集，定时广播"""
        await asyncio.sleep(2) # 错峰启动
        
        while self._running:
            try:
                if HAS_PSUTIL:
                    self.cpu_usage = psutil.cpu_percent(interval=None)
                    self.ram_usage = psutil.virtual_memory().percent
                    # 🌟 深度探测 1：抓取磁盘饱和度与进程存活时间
                    self.disk_usage = psutil.disk_usage('/').percent
                    self.uptime_sec = time.time() - psutil.Process().create_time()
                    
                # 获取事件总线积压量，评估系统是否“便秘”
                qsize = 0
                if hasattr(self.event_bus, '_active_tasks'):
                    qsize = len(self.event_bus._active_tasks)
                    
                active_tasks = len(asyncio.all_tasks())
                    
                # 广播物理真理事件
                event = SystemTelemetryEvent(
                    timestamp=self.context.now_ts,
                    source_plugin=self.plugin_id,
                    cpu_usage=self.cpu_usage,
                    ram_usage=self.ram_usage,
                    api_latency=self.latest_api_latency,
                    event_queue_size=qsize,
                    disk_usage=self.disk_usage,
                    active_tasks=active_tasks,
                    uptime_sec=self.uptime_sec
                )
                self.event_bus.publish(event)
                
            except Exception as e:
                logger.debug(f"遥测监控循环异常: {e}")
                
            await asyncio.sleep(self.poll_interval)