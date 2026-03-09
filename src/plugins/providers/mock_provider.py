import asyncio
import logging
import random
from typing import List, Dict, Any
from datetime import datetime

from core.component import BaseComponent
from src.core.models import StockEntity, TickEvent
from src.core.context import SystemContext
from src.core.event_bus import EventBus

logger = logging.getLogger("MockProvider")

# 🌟 1. 鸭子类型：不写任何继承，只要方法对得上，网关就会征用它！
class MockProvide(BaseComponent):
    """
    模拟行情数据流引擎 (IStreamingProvider)。
    专用于周末休市或断网环境下，提供永不枯竭的测试数据流。
    """
    # def __init__(self, event_bus: EventBus, context: SystemContext):
    #     self.event_bus = event_bus
    #     self.context = context
    #     # 模拟初始价格字典
    #     self._prices = {
    #         "AAPL": 180.0,
    #         "TSLA": 200.0,
    #         "NVDA": 800.0,
    #         "GOOGL": 150.0
    #     }
    #     # 🌟 后台异步任务管理器
    #     self.is_running = False
    #     self._tasks: List[asyncio.Task] = []
        
    def on_init(self):
        self._prices = {"AAPL": 180.0, "TSLA": 200.0, "NVDA": 800.0, "GOOGL": 150.0}
        self.is_running = False
        self._tasks = []

    async def startup(self) -> None:
        self.is_running = True
        logger.info("🟢 MockProvider 模拟行情引擎已就绪，等待网关扭开水龙头。")

    async def shutdown(self) -> None:
        self.is_running = False
        logger.info("🛑 正在停止 MockProvider 模拟引擎...")
        # 优雅取消所有在后台造数据的任务
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()
        logger.info("🛑 MockProvider 已安全关闭。")

    # ==========================================
    # 🌟 2. 契约方法：响应网关的订阅路由
    # ==========================================
    async def subscribe(self, symbols: List[str]) -> bool:
        """网关下达监听指令后，开始在后台喷射行情"""
        logger.info(f"🌊 [MockProvider] 收到订阅指令，开始生成连续心跳 Tick: {symbols}")
        
        for symbol in symbols:
            if symbol not in self._prices:
                self._prices[symbol] = random.uniform(50.0, 500.0)
                logger.debug(f"🆕 [MockProvider] 已为 {symbol} 初始化随机基准价: {self._prices[symbol]:.2f}")
            
            # 🌟 核心：为每个标的开启一个独立的“水泵”协程
            task = asyncio.create_task(self._generate_ticks(symbol))
            self._tasks.append(task)
            
        return True

    # ==========================================
    # 🌟 3. 异步推模式核心逻辑 (替换了旧的 fetch)
    # ==========================================
    async def _generate_ticks(self, symbol: str):
        """后台无尽循环，模拟真实交易所的连续撮合推送"""
        while self.is_running:
            # 兼容系统熔断（可选）
            if self.context.is_halted():
                await asyncio.sleep(1)
                continue

            # 模拟随机波动 (-0.5% ~ +0.5%)
            change = 1 + (random.random() - 0.5) * 0.01
            self._prices[symbol] *= change
            
            # 时间转换层：把时钟转换成字符串
            raw_time = self.context.now
            if isinstance(raw_time, (float, int)):
                formatted_time = datetime.fromtimestamp(raw_time).strftime('%Y-%m-%d %H:%M:%S')
            else:
                formatted_time = raw_time.strftime('%Y-%m-%d %H:%M:%S')
            
            # 构造标准实体
            entity = StockEntity(
                symbol=symbol,
                price=round(self._prices[symbol], 2),
                volume=random.randint(100, 10000),
                timestamp=formatted_time, 
                engine="MockProvider"  # 填补 Unknown 漏洞
            )
            
            # 打包成 Event 砸向总线
            tick = TickEvent(
                source_plugin="MockProvider",
                entity=entity
            )
            self.event_bus.publish(tick)
            
            # 🌟 模拟真实世界的时间流逝 (随机 1~3 秒来一个 Tick)
            await asyncio.sleep(random.uniform(1.0, 3.0))