import asyncio
import yaml
import logging
import sys
import os
from typing import cast
from src.core.ports import IProvider
from dotenv import load_dotenv

load_dotenv()

# 强制将当前目录加入路径
sys.path.append(os.getcwd())

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.registry import PluginRegistry
from src.core.models import TickEvent

# 配置日志
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("Main")

async def main():
    # 1. 初始化内核
    bus = EventBus()
    ctx = SystemContext()
    reg = PluginRegistry(bus, ctx)

    # 2. 注册控制台监听器
    async def on_tick(event: TickEvent):
        e = event.entity
        logger.info(f"⚡ [行情] {e.symbol:6} | 价格: {e.price:8.2f} | 时间: {e.timestamp}")

    bus.subscribe(TickEvent, on_tick)

    # 3. 加载配置
    try:
        with open("config.yaml", "r", encoding='utf-8') as f:
            config = yaml.safe_load(f)
    except Exception as e:
        logger.error(f"❌ 配置读取失败: {e}")
        return

    # 4. 装配并启动
    reg.load_from_config(config)
    await reg.start_all()
    
    # 5. 定位数据源
    provider = next((p for p in reg.plugins.values() if hasattr(p, 'fetch_details')), None)

    if not provider:
        logger.error("❌ 未找到有效 Provider")
        await reg.stop_all()
        return
    
    provider = cast(IProvider, provider)

    logger.info("🚀 系统点火成功！")

    # 6. 主循环
    watch_list = config.get("strategy_params", {}).get("watch_list", [])
    interval = config.get("strategy_params", {}).get("poll_interval", 1)

    try:
        while True:
            if not ctx.is_halted():
                await provider.fetch_details(watch_list)
            await asyncio.sleep(interval)
    except (asyncio.CancelledError, KeyboardInterrupt):
        logger.info("接收到停止信号...")
    finally:
        await reg.stop_all()
        logger.info("👋 系统已安全退出")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass