import os
import sys
import asyncio
import logging
import yaml
import inspect
import functools
import types
from dotenv import load_dotenv

# 强制将项目根目录加入路径
sys.path.append(os.getcwd())
load_dotenv(override=True)

from src.plugins.domain_events import NewsEvent
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import OrderEvent, ActionType, FillEvent, BaseEvent
from src.core.database import DatabaseManager
from src.plugins.brokers.futu_broker import FutuBroker
from src.plugins.analytics.data_recorder import DataRecorder

# 配置纯净测试日志
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s | %(levelname)-4.4s | %(name)-14.14s | %(message)s')
logger = logging.getLogger("TestSandbox")
logging.getLogger("futu").setLevel(logging.WARNING)

async def main():
    logger.info("🧪 正在启动 [下单到成交] 深度追踪沙盒测试 v2.1...")

    config_path = "config.yaml"
    with open(config_path, "r", encoding='utf-8') as f:
        config = yaml.safe_load(f)

    if "FutuBroker" in config.get("plugin_configs", {}):
        config["plugin_configs"]["FutuBroker"]["trd_env"] = "SIMULATE"

    bus = EventBus()
    ctx = SystemContext(config=config)
    main_loop = asyncio.get_running_loop()
    
    recorder = DataRecorder(event_bus=bus, context=ctx)
    recorder.event_bus, recorder.context = bus, ctx
    recorder.on_init()
    
    broker = FutuBroker(event_bus=bus, context=ctx)
    broker.event_bus, broker.context, broker.loop = bus, ctx, main_loop
    broker.on_init()
    ctx.plugins = {}
    ctx.plugins["DataRecorder"], ctx.plugins["FutuBroker"] = recorder, broker

    # ==========================================
    # 🕵️‍♂️ 核心修复：更优雅的劫持方式
    # ==========================================
    # 劫持 _publish_fill_event (同步回调)
    original_publish = broker._publish_fill_event
    def wrapped_publish(*args, **kwargs):
        # args[0] 是 self, 后面才是真正的参数
        logger.info(f"⚡ [内部追踪] _publish_fill_event 命中! 参数: {args[1:]}")
        return original_publish(*args, **kwargs)
    broker._publish_fill_event = types.MethodType(wrapped_publish, broker)


    await recorder.startup()
    await broker.startup()
    
    # fake_news = NewsEvent(
    #     timestamp=ctx.now_ts,
    #     source_plugin="TestSandbox",
    #     symbol="US.AAPL",  # 确保苹果在您的 watch_list 里
    #     title="BREAKING: Apple Announces $500 Billion Stock Buyback Program",
    #     content="Apple Inc. announced today a massive $500 billion share repurchase authorization, the largest in corporate history, signaling extreme confidence in future cash flows.",
    #     source="Bloomberg",
    #     published_ts=ctx.now_ts
    # )
    # logger.info("🚀 强行注入核弹级利好新闻测试...")
    # bus.publish(fake_news)

    fill_received = asyncio.Event()
    async def on_fill(event: FillEvent):
        logger.info(f"🎯 [探针命中] FillEvent 捕获成功: {event.symbol} x {event.filled_quantity}")
        fill_received.set()

    bus.subscribe(FillEvent, on_fill)
    await asyncio.sleep(3)

    test_symbol = "HK.00772"
    logger.info(f"🚀 发射必中买单 -> {test_symbol} @ 29.8")
    
    order = OrderEvent(
        signal_id="DIAG_ORD_999",
        symbol=test_symbol,
        action=ActionType.BUY,
        quantity=200,
        price=29.8
    )
    bus.publish(order)

    try:
        await asyncio.wait_for(fill_received.wait(), timeout=15.0)
        logger.info("🎉 数据链路闭环成功！")
    except asyncio.TimeoutError:
        logger.error("❌ 超时！依然没收到成交回报。")
        logger.error("💡 检查点：如果出现了 '⚡ [内部追踪]' 但没出现 '🎯 [探针命中]'，说明 DataRecorder 拒收。")
        logger.error("💡 检查点：如果连 '⚡ [内部追踪]' 都没有，说明 FutuBroker 内部 Handler 没触发。")

    await asyncio.sleep(1.5)
    db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
    db = DatabaseManager(db_path)
    rows = await db.fetch_all("SELECT * FROM trade_ledger ORDER BY timestamp DESC LIMIT 1")
    if rows: logger.info(f"✅ 数据库已记录: {rows[0]}")
    
    await broker.shutdown()
    await recorder.shutdown()

if __name__ == "__main__":
    asyncio.run(main())