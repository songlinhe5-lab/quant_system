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
@patch("time.time")  # 🌟 核心升级：强行操控系统的 time.time()，用于计算 proc_latency
async def test_api_latency_ema_calculation(mock_time, monitor_engine):
    """
    ⚔️ 数学压测：验证双维度 API 延迟 (Net & Proc) 的 EMA 平滑计算逻辑
    """
    # 确保监控引擎初始状态为 0
    monitor_engine.latest_net_latency = 0.0
    monitor_engine.latest_proc_latency = 0.0

    # ==========================================
    # 第一次模拟：网络延迟 0.5s，处理延迟 0.1s
    # ==========================================
    # 模拟本机执行计算时的绝对时间 (now_ts)
    mock_time.return_value = 1000.6  
    
    tick1 = TickEvent(
        source_plugin="FinnhubMarketProvider",
        timestamp=1000.5,  # 🌟 网关接收到数据的本地时间 (arrival_ts)
        entity=StockEntity(
            symbol="US.AAPL", price=150, volume=10, 
            timestamp=1000.0,  # 🌟 交易所撮合产生的物理时间 (entity.timestamp)
            engine="Finnhub"
        )
    ) 
    
    await monitor_engine._on_tick_for_latency(tick1)    
    
    # 【推演 1】：
    # 1. 网络延迟 = arrival_ts (1000.5) - entity.timestamp (1000.0) = 0.5s
    #    Net EMA: 0.0 * 0.8 + 0.5 * 0.2 = 0.1
    # 2. 处理延迟 = now_ts (1000.6) - arrival_ts (1000.5) = 0.1s
    #    Proc EMA: 0.0 * 0.8 + 0.1 * 0.2 = 0.02
    assert monitor_engine.latest_net_latency == pytest.approx(0.1)
    assert monitor_engine.latest_proc_latency == pytest.approx(0.02)
    
    # ==========================================
    # 第二次模拟：网络延迟 1.0s，处理延迟 0.3s
    # ==========================================
    # 模拟系统过了几秒后，处理第二个包的时刻
    mock_time.return_value = 1005.3  
    
    tick2 = TickEvent(
        source_plugin="FinnhubMarketProvider",
        timestamp=1005.0,  # 网关接收时间
        entity=StockEntity(
            symbol="US.AAPL", price=151, volume=10, 
            timestamp=1004.0,  # 交易所时间
            engine="Finnhub"
        )
    )
    
    await monitor_engine._on_tick_for_latency(tick2)
    
    # 【推演 2】：
    # 1. 网络延迟 = 1005.0 - 1004.0 = 1.0s
    #    Net EMA: 0.1 * 0.8 + 1.0 * 0.2 = 0.08 + 0.20 = 0.28
    # 2. 处理延迟 = 1005.3 - 1005.0 = 0.3s
    #    Proc EMA: 0.02 * 0.8 + 0.3 * 0.2 = 0.016 + 0.060 = 0.076
    assert monitor_engine.latest_net_latency == pytest.approx(0.28)
    assert monitor_engine.latest_proc_latency == pytest.approx(0.076)

@pytest.mark.asyncio
async def test_telemetry_broadcast_loop(monitor_engine, event_bus):
    """
    ⚔️ 链路压测：验证监控循环是否按时向总线无缝广播遥测事件
    """
    emitted_events = []
    
    async def catch_telemetry(e: SystemTelemetryEvent):
        emitted_events.append(e)
    event_bus.subscribe(SystemTelemetryEvent, catch_telemetry)
    
    if monitor_engine._monitor_task and not monitor_engine._monitor_task.done():
        monitor_engine._monitor_task.cancel()
        
    original_sleep = asyncio.sleep
    async def mock_sleep(delay):
        if delay >= 1.0:
            await original_sleep(0) 
        else:
            await original_sleep(delay)
    
    # 修改 patch 路径以匹配您的项目结构
    with patch('asyncio.sleep', side_effect=mock_sleep), \
         patch("src.plugins.providers.system_monitor_engine.HAS_PSUTIL", True), \
         patch("psutil.cpu_percent", return_value=45.5), \
         patch("psutil.virtual_memory") as mock_vm:
         
        mock_vm.return_value.percent = 82.3
        
        monitor_engine._monitor_task = asyncio.create_task(monitor_engine._telemetry_loop())
        await original_sleep(0.15)
        
    assert len(emitted_events) >= 1, "❌ 遥测引擎未能成功广播物理指标"
    
    latest_event = emitted_events[-1]
    # 🌟 核心修复：更新断言属性名
    assert latest_event.cpu_percent == 45.5
    assert latest_event.ram_percent == 82.3
    assert hasattr(latest_event, "queue_size")
    assert hasattr(latest_event, "net_latency_ms")