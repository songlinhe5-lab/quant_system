"""
量化系统主入口 (Main Entrypoint)
组装内核 -> 读取配置 -> 挂载插件 -> 启动生命周期
"""
import asyncio
import logging
import yaml
import sys

from src.core.event_bus import EventBus
from src.core.registry import PluginRegistry

# 配置基础日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

def load_config(path: str = "config.yaml") -> dict:
    """加载 YAML 配置 (实盘中会配合 dotenv 替换密钥)"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        logger.warning(f"⚠️ 未找到 {path}，将使用默认空配置启动。")
        return {"active_plugins": {}}

async def main():
    logger.info("=== 启动微内核智能量化中台 ===")
    
    # 1. 初始化系统内核心脏 (EventBus)
    bus = EventBus()
    
    # 2. 读取配置图纸
    config = load_config()
    
    # 3. 初始化注册中心并装配插件
    registry = PluginRegistry(event_bus=bus)
    registry.load_from_config(config)
    
    try:
        # 4. 触发所有插件的生命周期启动 (例如连上富途行情 WebSocket)
        await registry.startup_all()
        
        logger.info("🟢 系统已就绪，事件总线监听中... (按 Ctrl+C 退出)")
        
        # 5. 挂起主线程，保持系统永续运行
        # 在实盘中，这里可能还会跑一个 Watchdog 监控协程
        while True:
            await asyncio.sleep(1)
            
    except KeyboardInterrupt:
        logger.info("\n⚠️ 收到退出信号，准备安全停机...")
    finally:
        # 6. 优雅释放所有网络和数据库连接
        await registry.shutdown_all()
        logger.info("=== 系统已安全退出 ===")

if __name__ == "__main__":
    # 使用 asyncio 运行主协程
    asyncio.run(main())