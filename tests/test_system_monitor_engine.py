import pytest
import asyncio
from unittest.mock import patch, MagicMock

from src.core.models import TickEvent, StockEntity
from src.plugins.domain_events import SystemTelemetryEvent
from src.plugins.providers.system_monitor_engine import SystemMonitorEngine

@pytest.fixture
async def monitor_engine(event_bus, system_context):
    engine = SystemMonitorEngine(event_bus=event_bus, context=system_context)
    
    # 将采集频率设为极低以加速单测
    system_context.config.setdefault("plugin_configs", {})
    system_context.config["plugin_configs"]["SystemMonitorEngine"] = {"poll_interval": 0.05}
    
    engine.on_init()
    await engine.startup()
    yield engine
    await engine.shutdown()

@pytest.mark.asyncio
async def test_api_latency_ema_calculation(monitor_engine):
    """
    ⚔️ 数学压测：验证 API 延迟的 EMA 平滑计算逻辑
    """
    # 🌟 修复：利用依赖倒置，注入一个可以受我们控制的伪造时钟 (Mock Clock)
    class MockClock:
        def __init__(self, initial_ts: float):
            self.ts = initial_ts
            
        @property
        def now(self):
            from datetime import datetime, timezone
            # 返回 UTC 时间以保证 timestamp() 折算的绝对精准
            return datetime.fromtimestamp(self.ts, tz=timezone.utc)
        
    # 模拟系统的绝对现在时间
    test_clock = MockClock(1000.5)
    monitor_engine.context.clock = test_clock
    # 🌟 核心修复：必须模拟从流媒体源 (Finnhub) 发来的 Tick，否则计算将会被拦截剔除
    tick1 = TickEvent(
        source_plugin="FinnhubMarketProvider",
        entity=StockEntity(
        symbol="US.AAPL", price=150, volume=10, timestamp=1000.0, engine="Finnhub"
        )
    ) 
    tick1.timestamp = 1000.5 
    
    await monitor_engine._on_tick_for_latency(tick1)    # 强制本地到达时间，制造 0.5s 精准时差！
    
    # 首次计算: 0.0 * 0.8 + 0.5 * 0.2 = 0.1
    assert monitor_engine.latest_api_latency == pytest.approx(0.1)
    
    # 模拟第二个迟到了 1.0 秒的 Tick (此时 now_ts = 1001.0, tick = 1000.0)
    test_clock.ts = 1001.0
    tick2 = TickEvent(
        source_plugin="FinnhubMarketProvider",
        entity=StockEntity(symbol="US.AAPL", price=151, volume=10, timestamp=1000.0, engine="Finnhub")
    )
    tick2.timestamp = 1001.0     # 强制本地到达时间，制造 1.0s 精准时差！
    await monitor_engine._on_tick_for_latency(tick2)
    
    # 第二次计算: 0.1 * 0.8 + 1.0 * 0.2 = 0.08 + 0.20 = 0.28
    assert monitor_engine.latest_api_latency == pytest.approx(0.28)

@pytest.mark.asyncio
async def test_telemetry_broadcast_loop(monitor_engine, event_bus):
    """
    ⚔️ 链路压测：验证监控循环是否按时向总线无缝广播遥测事件
    """
    emitted_events = []
    
    # 🌟 修复 1：使用 async def 替代 lambda，防止 EventBus 异步调度崩溃
    async def catch_telemetry(e: SystemTelemetryEvent):
        emitted_events.append(e)
    event_bus.subscribe(SystemTelemetryEvent, catch_telemetry)
    
    # 🌟 修复 2：取消 fixture 中因原生 2 秒 sleep 而阻塞的任务
    if monitor_engine._monitor_task and not monitor_engine._monitor_task.done():
        monitor_engine._monitor_task.cancel()
        
    original_sleep = asyncio.sleep
    async def mock_sleep(delay):
        if delay >= 1.0:
            await original_sleep(0) # 将错峰启动的 2 秒初始等待极速压缩为 0
        else:
            await original_sleep(delay)
    
    # 为了避免 psutil 依赖，强行 Mock 获取到的值
    with patch('asyncio.sleep', side_effect=mock_sleep), \
         patch("src.plugins.providers.system_monitor_engine.HAS_PSUTIL", True), \
         patch("psutil.cpu_percent", return_value=45.5), \
         patch("psutil.virtual_memory") as mock_vm:
         
        mock_vm.return_value.percent = 82.3
        
        # 在加速时空内重新点火，此时 task 会使用被 Mock 的极速 sleep
        monitor_engine._monitor_task = asyncio.create_task(monitor_engine._telemetry_loop())
        
        # 让后台循环跑一小会儿 (0.05 秒一轮，原生 sleep 0.15 足够跑两到三轮)
        await original_sleep(0.15)
        
    assert len(emitted_events) >= 1, "❌ 遥测引擎未能成功广播物理指标"
    
    latest_event = emitted_events[-1]
    assert latest_event.cpu_usage == 45.5
    assert latest_event.ram_usage == 82.3
    # 断言包含了 EventQueue 指标
    assert hasattr(latest_event, "event_queue_size")