import argparse
import asyncio
from asyncio.log import logger
from logging.handlers import TimedRotatingFileHandler
import signal
import time
from typing import Any, Dict
import yaml
import logging
import sys
import os
from dotenv import load_dotenv

from src.core.llm.deepseek_provider import DeepSeekProvider
from src.core.llm.gemini_provider import GeminiProvider
from src.plugins.clients.futu.futu_client import FutuClient

# 1. 环境预加载
load_dotenv(override=True)
# 强制将当前目录加入路径，确保相对导入正常
sys.path.append(os.getcwd())

# 强行屏蔽第三方库的噪音
logging.getLogger('matplotlib').setLevel(logging.WARNING)

from src.plugins.clients.finnhub.finnhub_client import FinnhubClient
from src.plugins.domain_events import NotificationEvent
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.registry import PluginRegistry
from src.core.models import TickEvent

VERSION = "v0.7.1"

# ==========================================
# 🛡️ 日志系统配置 (维持渗透式设计)
# ==========================================
def setup_global_logger(console_level_str: str = "INFO"):
    log_dir = "logs"
    os.makedirs(log_dir, exist_ok=True)
    
    # 极简日志格式
    log_format = '%(asctime)s | %(levelname)-4.4s | %(name)-14.14s | %(message)s'
    formatter = logging.Formatter(log_format)
    
    console_level = getattr(logging, console_level_str.upper(), logging.INFO)
    
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG) 
    root_logger.handlers.clear()

    def create_filtered_handler(filename: str, level: int):
        filepath = os.path.join(log_dir, filename)
        handler = TimedRotatingFileHandler(
            filename=filepath, 
            when="midnight", 
            interval=1, 
            backupCount=30, 
            encoding="utf-8"
        )
        handler.setFormatter(formatter)
        handler.setLevel(level) 
        return handler

    # 挂载文件通道
    if console_level <= logging.DEBUG:
        root_logger.addHandler(create_filtered_handler("debug.log", logging.DEBUG))
    if console_level <= logging.INFO:
        root_logger.addHandler(create_filtered_handler("info.log", logging.INFO))
    if console_level <= logging.WARNING:
        root_logger.addHandler(create_filtered_handler("warn.log", logging.WARNING))
    
    root_logger.addHandler(create_filtered_handler("error.log", logging.ERROR))

    # 终端输出
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(console_level)
    root_logger.addHandler(console_handler)

    # 第三方库噪音消除
    noisy_loggers = ["aiosqlite", "yfinance", "urllib3", "peewee", "websockets", "futu", "matplotlib"]
    for logger_name in noisy_loggers:
        logging.getLogger(logger_name).setLevel(logging.WARNING)

    logging.getLogger("AIAgentStrategy").setLevel(logging.INFO)
    logging.info(f"📝 渗透式日志引擎点火！级别: {console_level_str}")
    
def mount_llm_clients(context: SystemContext, config: Dict[str, Any]):
    """
    🌐 在系统上下文中挂载全局大模型服务池
    """
    context.llm_clients = {}
    sys_conf = config.get("system", {})
    
    # 挂载 DeepSeek
    deepseek_key = os.getenv("DEEPSEEK_API_KEY", "")
    if deepseek_key:
        ds_model = sys_conf.get("deepseek_model", "deepseek-v4-flash")
        context.llm_clients["deepseek"] = DeepSeekProvider(api_key=deepseek_key, model_name=ds_model)
        
    # 挂载 Gemini
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    if gemini_key:
        gem_model = sys_conf.get("gemini_model", "gemini-1.5-pro")
        context.llm_clients["gemini"] = GeminiProvider(api_key=gemini_key, model_name=gem_model)

    if context.llm_clients:
        logger.info(f"🧠 [系统基建] 全局大模型服务池已挂载: {list(context.llm_clients.keys())}")
    else:
        logger.warning("⚠️ [系统基建] 未检测到任何大模型 API KEY，AI 相关功能将被锁定！")

# ==========================================
# 🚀 核心执行引擎
# ==========================================
async def main():
    # 1. 读取配置文件
    try:
        config_path = "config.yaml"
        with open(config_path, "r", encoding='utf-8') as f:
            config = yaml.safe_load(f)
    except Exception as e:
        print(f"❌ 配置文件 {config_path} 读取失败: {e}")
        return

    # 2. 初始化核心总线与上下文
    # 🌟 数据库管理职责已剥离至 DataRecorder 插件，此处不再实例化 DatabaseManager
    bus = EventBus()
    ctx = SystemContext(config=config)
    
    # 3. 挂载基础设施 (大模型客户端等)
    mount_llm_clients(ctx, config)
    
    # 3. 插件注册与生命周期管理
    reg = PluginRegistry(bus, ctx) 
    
    last_tick_log_time = {}
    # 注册一个简单的控制台行情监听器用于可视化调试
    async def on_tick_debug(event: TickEvent):
        now = time.time()
        last_time = last_tick_log_time.get(event.entity.symbol, 0)
        # 🚨 节流阀：同一个标的，每隔 5 秒才允许打印一次 Tick 日志
        if now - last_time > 5.0:
            e = event.entity
            logging.debug(f"⚡ [行情流] {e.symbol:5} |现价: {e.price:8.2f} | 引擎: {e.engine:5} | 时间: {e.datetime_str}")
            last_tick_log_time[event.entity.symbol] = now
    
    bus.subscribe(TickEvent, on_tick_debug)

    # 4. 启动系统
    try:
        reg.load_from_config(config)
        logger.info(f"🚀 正在点火实盘执行引擎... [当前版本: {VERSION}]")
        await reg.start_all()
        
        # 广播点火成功通知
        dashboard_url = config.get("system", {}).get("dashboard_url", "http://154.23.243.83:8501/")
        startup_notice = NotificationEvent(
            source_plugin="Main",
            msg_type="INFO",
            title="🚀 Quant Empire 引擎点火成功",
            content=f"核心交易总线已完全挂载。\n\n📊 实时监控入口：{dashboard_url}",
            timestamp=ctx.now_ts
        )
        bus.publish(startup_notice)
        
        logger.info("🟢 系统进入无限监听状态 (按 Ctrl+C 触发平滑关机)")

        # 5. 关机信号处理
        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()

        def signal_handler():
            logger.warning("🛑 收到终止信号，准备执行平滑关机...")
            stop_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, signal_handler)

        # 维持运行
        await stop_event.wait()

    except Exception as e:
        logger.error(f"❌ 系统运行异常: {e}", exc_info=True)
    finally:
        # 执行分层关机序列
        await stratified_shutdown(reg, bus, ctx)

async def stratified_shutdown(registry, event_bus, context):
    """
    分层平滑关机序列：确保业务先停，账本结算，史官最后存盘。
    """
    logger.info("🔻 启动分层平滑关机序列...")

    all_plugins = list(registry.plugins.values()) if hasattr(registry, 'plugins') else []

    # 第一阶段：停止“大脑”和“水源”（策略与行情）
    # 目的：停止产生新的信号和行情
    logger.info("⏳ 第一阶段：正在停止策略与行情引擎...")
    strategy_tasks = []
    for p in all_plugins:
        # 通过路径或类名识别策略和行情提供商
        p_type = str(type(p)).lower()
        if "strategies" in p_type or "providers" in p_type or "brokers" in p_type:
            strategy_tasks.append(asyncio.create_task(p.shutdown()))
    
    if strategy_tasks:
        await asyncio.gather(*strategy_tasks, return_exceptions=True)

    # 第二阶段：停止“账本”和“风控”（交易执行层）
    # 目的：处理完飞行中的订单，生成最后快照
    logger.info("⏳ 第二阶段：正在结算账本与风控状态...")
    execution_tasks = []
    for p in all_plugins:
        p_type = str(type(p)).lower()
        if "portfolio" in p_type or "risk" in p_type:
            # 排除 DataRecorder，它需要最后关闭
            if "datarecorder" not in p_type:
                execution_tasks.append(asyncio.create_task(p.shutdown()))
    
    if execution_tasks:
        await asyncio.gather(*execution_tasks, return_exceptions=True)

    # 第三阶段：清理总线队列
    # 确保所有最后时刻产生的 FillEvent/SnapshotEvent 被 DataRecorder 消费
    logger.info("🕒 等待事件总线清空待处理队列...")
    await event_bus.wait_until_complete()

    # 第四阶段：停止“史官”（数据持久化层）
    # 🌟 最后关闭 DataRecorder，确保存下前几个阶段产生的所有真理
    logger.info("⏳ 第三阶段：正在保存历史记忆并关闭数据库...")
    for p in all_plugins:
        if "datarecorder" in str(type(p)).lower():
            await p.shutdown()

    # 第五阶段：销毁基础设施
    await registry.stop_all()
    await event_bus.stop()
    
    # 🌟 第六阶段：释放全局网络单例底层连接 (核心修复点)
    logger.info("🔌 第六阶段：正在统一切断底层物理网络单例...")
    try:
        # 释放 Finnhub REST/WS 引擎 (异步)
        finnhub = FinnhubClient() 
        await finnhub.close()
        
        # 释放 Futu OpenD 引擎 (同步)
        futu = FutuClient()
        futu.close() 
    except Exception as e:
        logger.error(f"❌ 释放全局单例时发生异常: {e}")
        
    logger.info(f"👋 所有层级已安全脱钩。Quant System Out. [Version: {VERSION}]")

if __name__ == "__main__":
    # 开启 Asyncio 严格调试模式，专门抓取未 awaited 的协程和未关闭的 Socket
    loop = asyncio.get_event_loop()
    # 🚨 核心雷达：任何连续霸占 CPU 超过 0.1 秒 (100毫秒) 的函数，都会被立刻打印到日志中！
    loop.slow_callback_duration = 0.1  
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    
    
    # 配置命令行参数
    parser = argparse.ArgumentParser(description="AI Quant Trading System")
    parser.add_argument('--log-level', type=str, default='INFO', help='设置全局日志级别')
    args = parser.parse_args()

    # 初始化日志引擎
    setup_global_logger(args.log_level)
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    finally:
        # 🌟 终极物理防线：无视任何卡死的底层 C++ 线程或 YFinance 线程池，强行结束进程
        logging.info("💥 执行系统级物理斩断，释放所有底层句柄。")
        logging.shutdown()
        os._exit(0)