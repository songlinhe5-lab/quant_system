import argparse
import asyncio
import signal
from matplotlib.units import registry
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

# 1. 解析命令行参数
parser = argparse.ArgumentParser(description="AI Quant Trading System")
parser.add_argument(
    '--log-level', 
    type=str, 
    default='INFO', 
    choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
    help='设置全局日志级别'
)
args = parser.parse_args()

# 配置日志
numeric_level = getattr(logging, args.log_level.upper(), None)
logging.basicConfig(
    level=numeric_level, 
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout) # 确保输出到控制台
        # 未来你还可以加一行 logging.FileHandler('system.log') 将日志存入文件
    ]
)
logger = logging.getLogger("Main")

logger.info(f"⚙️ 系统日志级别已设置为: {args.log_level}")
async def main():
    # 🚨 1. 优先读取配置文件 (必须最先执行！)
    try:
        with open("config.yaml", "r", encoding='utf-8') as f:
            config = yaml.safe_load(f)
    except Exception as e:
        logger.error(f"❌ 配置读取失败: {e}")
        return

    # 🚨 2. 初始化内核，并把 config 注入到上下文中！(修复空字典的核心)
    bus = EventBus()
    ctx = SystemContext(config=config)  
    reg = PluginRegistry(bus, ctx)

    # 3. 注册控制台监听器
    async def on_tick(event: TickEvent):
        e = event.entity
        # 加个特殊标识，让你一眼看出是哪个底层数据源推送的
        source = event.source_plugin.split('_')[-1] if '_' in event.source_plugin else 'Unknown'
        logger.debug(f"⚡ [行情流] {e.symbol:5} | 现价: {e.price:8.2f} | 引擎: {source:10} | 时间: {e.timestamp}")

    bus.subscribe(TickEvent, on_tick)

    # 4. 装配并启动
    reg.load_from_config(config)
    logger.info("🚀 正在点火实盘执行引擎...")
    await reg.start_all()
    
    logger.info("🟢 实盘交易总线已完全激活，系统进入无限监听状态 (按 Ctrl+C 退出)")
    
    # # === 🚀 新增测试发单代码 ===
    # logger.info("🧪 [系统自检] 准备在 5 秒后向总线发射一笔模拟订单...")
    
    # async def fire_test_signal():
    #     await asyncio.sleep(5) # 给系统 5 秒钟建连
    #     from src.core.models import OrderEvent, ActionType
    #     test_order = OrderEvent(
    #         event_id="TEST-ORDER-001",
    #         source_plugin="SystemStartupTest",
    #         signal_id="TEST-SIG-001",
    #         symbol="AAPL",
    #         action=ActionType.BUY,
    #         quantity=1,
    #         price=260.0,
    #     )
    #     logger.info("🚀 [系统自检] 正在向富途抛出买入指令！")
    #     bus.publish(test_order)
        
    # # 挂载这个 5 秒后的定时任务
    # asyncio.create_task(fire_test_signal())
    # # === 新增测试发单代码结束 ===
    
    # # 5. 定位数据源
    # provider = next((p for p in reg.plugins.values() if hasattr(p, 'fetch_details')), None)

    # if not provider:
    #     logger.error("❌ 未找到有效 Provider")
    #     await reg.stop_all()
    #     return
    
    # provider = cast(IProvider, provider)

    # logger.info("🚀 系统点火成功！")
    
    # raw_params = config.get("strategy_params", {})
    # logger.info(f"🔍 [诊断] 原始 strategy_params 内容: {raw_params}")

    # # 6. 主循环
    # watch_list = config.get("strategy_params", {}).get("watch_list", [])
    # interval = config.get("strategy_params", {}).get("poll_interval", 1)
    
    # # 🚨 增加强力诊断哨兵：一眼看穿 YAML 配置是否生效！
    # logger.info(f"🔍 [诊断] 当前解析到的 watch_list: {watch_list}")
    # if not watch_list:
    #     logger.error("❌ 致命错误: watch_list 为空！请立刻检查 config.yaml 中 strategy_params 节点的缩进！")
    #     await reg.stop_all()
    #     return

    # try:
    #     while True:
    #         # # 优雅防御：如果 context 还没实现 is_halted，默认不熔断
    #         # is_halted = getattr(ctx, 'is_halted', lambda: False)()
    #         # if not is_halted:
    #         #     await provider.fetch_details(watch_list)
    #         # # await asyncio.sleep(interval)
    #         # await ctx.clock.sleep(interval)
    #         await asyncio.sleep(1)
    # except (asyncio.CancelledError, KeyboardInterrupt):
    #     logger.info("接收到停止信号...")
    # finally:
    #     await reg.stop_all()
    #     logger.info("👋 系统已安全退出")
    
    # 获取当前运行的事件循环
    loop = asyncio.get_running_loop()
    
    # 创建一个事件，用于控制主程序的退出
    stop_event = asyncio.Event()

    # 定义关机回调函数
    def ask_exit(signame):
        logger.warning(f"🛑 收到系统信号 {signame}，正在启动平滑关机序列(Graceful Shutdown)...")
        stop_event.set()

    # 注册系统信号 (适配 Mac/Linux)
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, ask_exit, sig.name)

    try:
        # 系统进入无限挂起，直到收到 Ctrl+C (SIGINT)
        await stop_event.wait()
        
    finally:
        # ==========================================
        # 🔻 终极防弹级：平滑关机序列 (Graceful Shutdown)
        # ==========================================
        logger.info("🔻 系统主脑下线，开始触发各级子模块的收尾协议 (shutdown)...")
        shutdown_coros = []
        
        # 🌟 修复：使用你真实的 registry.plugin_instances 结构
        # 🌟 修复：使用你真实的 registry.plugins 结构
        if hasattr(reg, 'plugins'):
            for plugin_name, plugin_instance in reg.plugins.items():
                if hasattr(plugin_instance, 'shutdown') and callable(plugin_instance.shutdown):
                    shutdown_coros.append(plugin_instance.shutdown())
                        
        # 执行所有收集到的 shutdown 协程
        if shutdown_coros:
            logger.info(f"⏳ 正在通知 {len(shutdown_coros)} 个核心模块完成收尾 (含生成资金曲线)...")
            # 兼容高版本 Python (3.11+)：必须将协程包装为 Task 才能传给 asyncio.wait
            tasks = [asyncio.create_task(coro) for coro in shutdown_coros]
            await asyncio.wait(tasks, timeout=10.0)
            
        logger.info("👋 物理隔离完成，所有进程已安全切断。Quant System Out.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass