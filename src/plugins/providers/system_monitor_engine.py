import logging
import asyncio
import os
import time
import tracemalloc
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
    4. 评估 EventBus 队列拥堵情况，并广播 SystemTelemetryEvent
    5. 🌟 挂载全局 tracemalloc 探针，防范系统级内存泄露。。
    """
    plugin_id = "SystemMonitorEngine"

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("SystemMonitorEngine", {})
        self.poll_interval = config.get("poll_interval", 5.0)
        
        self.cpu_usage = 0.0
        self.ram_usage = 0.0
        self.disk_usage = 0.0
        self.uptime_sec = 0.0
        
        # 🌟 拆分为双维度延迟
        self.latest_net_latency = 0.0   # 网络/柜台延迟
        self.latest_proc_latency = 0.0  # 系统处理延迟
        
        self._running = False
        self._monitor_task = None
        self._memory_task = None
        self._start_time = time.time()
        self.snapshot1 = None

    async def startup(self) -> None:
        self._running = True
        
        # 监听 Tick 仅仅是为了计算网络往返延迟
        self.event_bus.subscribe(TickEvent, self._on_tick_for_latency)
        
        if not HAS_PSUTIL:
            logger.warning("⚠️ 未安装 psutil，系统硬件遥测将以 0.0 降级运行。建议执行: pip install psutil")
            
        logger.info("🖥️ MISSION CONTROL - 系统级硬件与网络遥测引擎已点火！")
        
        if not self._monitor_task or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._telemetry_loop())
            
        # 2. 启动内存追踪（设置捕获深度为 10 帧）
        tracemalloc.start(10)
        self.snapshot1 = None
        # 🌟 核心修复 2：使用独立的 _memory_task 挂载内存巡逻协程
        if not self._memory_task or self._memory_task.done():
            self._memory_task = asyncio.create_task(self._memory_diff_loop())

    async def shutdown(self) -> None:
        self._running = False
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        
        if self._memory_task and not self._memory_task.done():
            self._memory_task.cancel()
            
        # 停止 tracemalloc，释放其底层占用的 C 内存！
        if tracemalloc.is_tracing():
            tracemalloc.stop()
        logger.info("🖥️ 系统遥测引擎已安全静默。")

    async def _on_tick_for_latency(self, event: TickEvent):
        """计算底层 API 传输到总线的物理延迟 (Tick 级)"""
        
        # 🌟 核心拦截 1：只评估真正的流媒体实时源，彻底剔除 YFinance 等基于 K 线/轮询的源！
        # 轮询源的 timestamp 通常是 K 线起始时间，计算延迟毫无意义且会严重污染数据。
        if getattr(event.entity, 'engine', '') not in ["Finnhub", "FutuOpenD"]:
            return
            
        now_ts = time.time()
        if event.entity.timestamp > 0:
            # 🌟 逻辑修复：精准拆分两个维度的延迟
            # arrival_ts: 网关接收时间; event.entity.timestamp: 交易所撮合时间
            arrival_ts = event.timestamp if (event.timestamp and event.timestamp > 0) else now_ts
            
            # 1. 网络延迟: 交易所 -> 本机网关
            net_delay = max(0.0, arrival_ts - event.entity.timestamp)
            
            # 2. 处理延迟: 本机网关 -> 监控引擎感知 (反映 EventBus 积压)
            proc_delay = max(0.0, now_ts - arrival_ts)
            
            # 🌟 核心拦截 2：消除历史数据补发的污染 (阈值 10 秒)
            if net_delay <= 10.0:
                # 简单指数平滑 (EMA)，分别更新两个维度
                self.latest_net_latency = (self.latest_net_latency * 0.8) + (net_delay * 0.2)
                self.latest_proc_latency = (self.latest_proc_latency * 0.8) + (proc_delay * 0.2)

    async def _telemetry_loop(self):
        """核心监控循环：高频采集，定时广播"""
        await asyncio.sleep(2) # 错峰启动
        
        while self._running:
            try:
                if HAS_PSUTIL:
                    self.cpu_usage = psutil.cpu_percent(interval=None)
                    self.ram_usage = psutil.virtual_memory().percent
                    # 🌟 深度探测 1：抓取磁盘饱和度与进程存活时间
                    self.disk_usage = psutil.disk_usage(os.path.abspath(os.sep)).percent
                    self.uptime_sec = time.time() - self._start_time
                    
                # 获取事件总线积压量，评估系统是否“便秘”
                qsize = 0
                if hasattr(self.event_bus, '_active_tasks'):
                    qsize = len(self.event_bus._active_tasks)
                    
                active_tasks = len(asyncio.all_tasks())
                    
                # 广播物理真理事件
                event = SystemTelemetryEvent(
                    timestamp=self.context.now_ts,
                    source_plugin=self.plugin_id,
                    cpu_percent=self.cpu_usage,
                    ram_percent=self.ram_usage,
                    # 将秒转换为毫秒，方便大屏渲染
                    net_latency_ms=self.latest_net_latency * 1000, 
                    proc_latency_ms=self.latest_proc_latency * 1000,
                    queue_size=qsize,
                    disk_usage=self.disk_usage,
                    active_tasks=active_tasks,
                    uptime_sec=self.uptime_sec
                )
                self.event_bus.publish(event)
                
            except Exception as e:
                logger.debug(f"遥测监控循环异常: {e}")
                
            await asyncio.sleep(self.poll_interval)
            
    async def _memory_diff_loop(self):
        """🌟 专门抽离的内存探针守护协程"""
        while self._running:
            try:
                # 生产环境建议设置为 3600 (1小时)，测试期间可改小以加速定位
                await asyncio.sleep(3600)  
                
                snapshot2 = tracemalloc.take_snapshot()
                if self.snapshot1 is not None:
                    # 对比快照，提取增量最大的前 10 行代码
                    top_stats = snapshot2.compare_to(self.snapshot1, 'lineno')
                    logger.warning("🚨 [内存泄漏侦测] 过去一小时内内存分配增量 TOP 5 代码行:")
                    for stat in top_stats[:5]:
                        logger.warning(str(stat))
                
                # 更新基准快照
                self.snapshot1 = snapshot2
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"内存泄漏侦测循环异常: {e}")
                await asyncio.sleep(60)