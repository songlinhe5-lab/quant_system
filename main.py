import argparse
import asyncio
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
import signal
import yaml
import logging
import time

# 强行把画图库和字体的嘴巴堵上，只允许它报警告或错误
logging.getLogger('matplotlib').setLevel(logging.WARNING)
import sys
import os
from typing import cast
from dotenv import load_dotenv

load_dotenv(override=True)

# 强制将当前目录加入路径
sys.path.append(os.getcwd())

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.registry import PluginRegistry
from src.core.models import TickEvent, NotificationEvent
from src.core.database import DatabaseManager

VERSION = "v0.5.0"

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

# ==========================================
# 🛡️ 自定义日志路由器 (Filters)
# ==========================================
class ExactLevelFilter(logging.Filter):
    """精确路由：只放行绝对匹配该级别的日志"""
    def __init__(self, level):
        super().__init__()
        self.level = level

    def filter(self, record):
        return record.levelno == self.level

class MinLevelFilter(logging.Filter):
    """底线路由：放行大于等于该级别的日志 (专门给 ERROR/CRITICAL 用)"""
    def __init__(self, min_level):
        super().__init__()
        self.min_level = min_level

    def filter(self, record):
        return record.levelno >= self.min_level

def setup_global_logger(console_level_str: str = "INFO"):
    """
    分层渗透式日志引擎 (绑定控制台级别控制开关)：
    - console_level == DEBUG: 输出所有 log 文件。
    - console_level == INFO:  输出 info.log, warn.log, error.log (禁用 debug.log)。
    - console_level == WARN:  输出 warn.log, error.log (禁用 debug/info.log)。
    """
    log_dir = "logs"
    os.makedirs(log_dir, exist_ok=True)
    
    # log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    # %(name)-20s: 模块名左对齐，强制占 20 个字符 (适配最长的 AKShareNewsProvider)
    # %(levelname)-7s: 日志级别左对齐，强制占 7 个字符 (适配最长的 WARNING)
    # log_format = '%(asctime)s | %(name)-20s | %(levelname)-7s | %(message)s'
    # 2. 极简格式定义：
    # %(levelname)-4.4s: 左对齐，最多只留4个字母 (INFO, WARN, ERRO, DEBU)
    # %(name)-14.14s: 左对齐，最多只留14个字母 (超出自动截断，比如 AKShareNewsPr)
    log_format = '%(asctime)s | %(levelname)-4.4s | %(name)-14.14s | %(message)s'
    formatter = logging.Formatter(log_format)
    
    # 1. 解析控制台等级作为全局“最小可见”阈值
    console_level = getattr(logging, console_level_str.upper(), logging.INFO)
    
    # 2. 核心底座：接管根 Logger 并设为最低级别
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG) 
    root_logger.handlers.clear()

    # 3. 辅助工具：创建按等级过滤的 Handler
    def create_filtered_handler(filename: str, level: int):
        filepath = os.path.join(log_dir, filename)
        handler = TimedRotatingFileHandler(
            filename=filepath, 
            when="midnight", 
            interval=1, 
            backupCount=30, 
            encoding="utf-8"
        )
        handler.suffix = "%Y-%m-%d"
        handler.setFormatter(formatter)
        handler.setLevel(level) 
        return handler

    # ==========================================
    # 🚰 挂载渗透式物理落盘通道 (带动态门槛检查)
    # ==========================================
    
    # 🌟 关键逻辑：仅当 console_level 低于或等于目标文件等级时，才挂载该 Handler
    # 例如：如果 console_level 是 INFO(20)，那么 DEBUG(10) 的文件就不会被挂载
    
    if console_level <= logging.DEBUG:
        root_logger.addHandler(create_filtered_handler("debug.log", logging.DEBUG))
    
    if console_level <= logging.INFO:
        root_logger.addHandler(create_filtered_handler("info.log", logging.INFO))
    
    if console_level <= logging.WARNING:
        root_logger.addHandler(create_filtered_handler("warn.log", logging.WARNING))
        
    # Error 级别始终挂载，作为最后的黑匣子
    root_logger.addHandler(create_filtered_handler("error.log", logging.ERROR))

    # ==========================================
    # 🖥️ 终端控制台输出 (Console)
    # ==========================================
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(console_level)
    root_logger.addHandler(console_handler)

    # ==========================================
    # 🔇 第三方库全局消音器
    # ==========================================
    noisy_loggers = ["aiosqlite", "yfinance", "urllib3", "peewee", "websockets", "futu", "matplotlib"]
    for logger_name in noisy_loggers:
        logging.getLogger(logger_name).setLevel(logging.WARNING)

    # 策略心跳保持 INFO，不让 DEBUG 刷屏
    logging.getLogger("AIAgentStrategy").setLevel(logging.INFO)

    status_msg = f"📝 渗透式日志引擎点火！控制台级别: {console_level_str} | "
    active_logs = [h.baseFilename.split('/')[-1] for h in root_logger.handlers if isinstance(h, TimedRotatingFileHandler)]
    logging.info(status_msg + f"活跃文件: {', '.join(active_logs)}")
async def main():
    # 🚨 1. 优先读取配置文件 (必须最先执行！)
    try:
        with open("config.yaml", "r", encoding='utf-8') as f:
            config = yaml.safe_load(f)
    except Exception as e:
        logger.error(f"❌ 配置读取失败: {e}")
        return

    # ==========================================
    # 2. 挂载全局数据库管家 (Global Database Manager)
    # ==========================================
    project_root = Path(__file__).resolve().parent
    data_dir = os.path.join(project_root, "data")
    os.makedirs(data_dir, exist_ok=True)
    db_path = os.path.join(data_dir, "quant_system.db")
    
    db_manager = DatabaseManager(db_path)
    logger.info(f"💾 全局数据库引擎已挂载: {db_path}")
    
    # 🌟 关键：启动时自举建表！无论把系统部署到哪里，都不怕表不存在了
    await db_manager.init_tables()

    # ==========================================
    # 3. 初始化内核，执行依赖注入 (Dependency Injection)
    # ==========================================
    bus = EventBus()
    ctx = SystemContext(config=config)
    
    # 🌟 将数据库管家注入全局上下文，所有插件将共享此实例！
    ctx.db = db_manager
    
    # ==========================================
    # 4. 装配并启动所有插件
    # ==========================================
    reg = PluginRegistry(bus, ctx)

    # 3. 注册控制台监听器
    async def on_tick(event: TickEvent):
        e = event.entity
        logger.debug(f"⚡ [行情流] {e.symbol:5} | 现价: {e.price:8.2f} | 引擎: {e.engine:10} | 时间: {e.datetime_str}")

    bus.subscribe(TickEvent, on_tick)

    # 4. 装配并启动
    reg.load_from_config(config)
    logger.info(f"🚀 正在点火实盘执行引擎... [当前版本: {VERSION}]")
    await reg.start_all()
    
    logger.info("🟢 实盘交易总线已完全激活，系统进入无限监听状态 (按 Ctrl+C 退出)")
    
    # ==========================================
    # 🌟 极客新增：全系统点火广播 (带全息大屏入口)
    # ==========================================
    try:
        dashboard_url = "http://154.23.243.83:8501/"
        startup_notice = NotificationEvent(
            source_plugin="Main",
            timestamp=ctx.now_ts,
            msg_type="INFO",
            title="🚀  Quant Empire 引擎点火成功",
            content=f"[战报]核心交易总线与风控防火墙已全面挂载。\n\n📊 实时监控指挥舱入口：\n{dashboard_url}"
        )
        bus.publish(startup_notice)
    except Exception as e:
        logger.error(f"❌ 点火通知广播失败: {e}")
    # ==========================================
    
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
        logger.info("🔻 系统主脑下线，启动分层平滑关机序列...")
        
        # 1. 提取所有插件
        all_plugins = []
        if 'reg' in locals() and hasattr(reg, 'plugins'):
            all_plugins = list(reg.plugins.values())

        # 2. 第一阶段：关闭业务逻辑插件 (策略、模拟器、画图引擎等)
        # 我们先让这些会产生消息的插件先完成收尾
        business_tasks = []
        gateways = [] # 留待最后关闭的网关类插件
        
        for p in all_plugins:
            # 识别哪些是通知网关或核心服务
            name = p.__class__.__name__
            if name in ["NotificationProvider", "EventBus"]:
                gateways.append(p)
            elif hasattr(p, 'shutdown'):
                business_tasks.append(asyncio.create_task(p.shutdown()))

        if business_tasks:
            logger.info(f"⏳ 正在同步业务模块状态 ({len(business_tasks)}个)...")
            await asyncio.wait(business_tasks, timeout=5.0)

        # 🌟 核心：给事件总线一点缓冲时间，确保所有已发布的事件处理完
        # 假设你的 bus 实例在 main 作用域内可见
        if 'bus' in locals():
            logger.info("🕒 等待事件总线清空待处理队列...")
            await bus.wait_until_complete()

        # 3. 第二阶段：最后关闭通知网关和底层连接
        gateway_tasks = [asyncio.create_task(p.shutdown()) for p in gateways if hasattr(p, 'shutdown')]
        if gateway_tasks:
            logger.info(f"📱 正在切断移动端战略指挥室连接...")
            await asyncio.wait(gateway_tasks, timeout=3.0)
            
        # if 'db_manager' in locals():
        #     await db_manager.shutdown()
            
        logger.info("👋 所有层级已安全脱钩。Quant System Out.")
        
async def graceful_shutdown(active_plugins, context, event_bus):
    """
    统一平滑关机序列：确保史官最后下岗，数据不丢失
    """
    logger.info("🔻 启动分层平滑关机序列...")

    # 1. 第一阶段：停止“大脑”和“水源”（策略与行情）
    # 目的：停止产生新的交易信号和行情输入
    logger.info("⏳ 正在停止策略与行情引擎...")
    for plugin in active_plugins:
        if "strategies" in str(type(plugin)) or "providers" in str(type(plugin)):
            await plugin.shutdown()

    # 2. 第二阶段：停止“账本”和“风控”（交易执行层）
    # 目的：确保飞行中的订单处理完毕，并计算最后一份账单
    logger.info("⏳ 正在结算账本与风控状态...")
    for plugin in active_plugins:
        if "portfolio" in str(type(plugin)) or "risk" in str(type(plugin)):
            await plugin.shutdown()

    # 3. 第三阶段：停止“史官”和“分析师”（数据持久化层）
    # 💡 极其重要：DataRecorder 必须在 Portfolio 之后关闭，才能存下最后一次快照
    logger.info("⏳ 正在保存历史记忆与生成战报...")
    for plugin in active_plugins:
        if "analytics" in str(type(plugin)):
            await plugin.shutdown()

    # 4. 第四阶段：摧毁基础设施
    logger.info("⏳ 正在断开数据库与总线连接...")
    if context.db:
        await context.db.close()
    await event_bus.stop()

    logger.info(f"👋 所有层级已安全脱钩。Quant System Out. [当前版本: {VERSION}]")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()
    setup_global_logger(args.log_level)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass