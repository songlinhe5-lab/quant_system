import asyncio
import logging
import random
from typing import List, Dict, Any
from datetime import datetime

from src.core.models import StockEntity, TickEvent
from src.core.ports import IProvider
from src.core.context import SystemContext
from src.core.event_bus import EventBus

logger = logging.getLogger("mock_provider")

class MockProvider(IProvider):
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        # 模拟初始价格字典
        self._prices = {
            "AAPL": 180.0,
            "TSLA": 200.0,
            "NVDA": 800.0,
            "GOOGL": 150.0
        }

    async def startup(self) -> None:
        logger.info("✅ MockProvider 模拟行情引擎已就绪。")

    async def shutdown(self) -> None:
        logger.info("🛑 MockProvider 已安全关闭。")

    async def fetch_universe(self, filters: Dict[str, Any]) -> List[str]:
        """返回当前模拟的所有股票代码"""
        return list(self._prices.keys())

    async def fetch_details(self, symbols: List[str]) -> List[StockEntity]:
        """[SOP Step 4] 核心逻辑：模拟价格波动并生成事件"""
        if self.context.is_halted():
            logger.warning("⚠️ 系统已熔断，Mock 价格停止更新。")
            return []

        entities = []
        for symbol in symbols:
            if symbol not in self._prices:
                self._prices[symbol] = random.uniform(100, 500)
                logger.info(f"🆕 [MockProvider] 已为 {symbol} 初始化基准价: {self._prices[symbol]:.2f}")
                
            if symbol in self._prices:
                # 模拟随机波动 (-0.5% ~ +0.5%)
                change = 1 + (random.random() - 0.5) * 0.01
                self._prices[symbol] *= change
                
                # 构造标准实体
                entity = StockEntity(
                    symbol=symbol,
                    price=round(self._prices[symbol], 2),
                    volume=random.randint(100, 10000),
                    timestamp=self.context.clock.now() # 使用时钟插件的时间
                )
                entities.append(entity)
                
                # 发布 TickEvent 到总线
                tick = TickEvent(
                    event_id=f"MOCK_TICK_{symbol}_{int(datetime.now().timestamp())}",
                    source_plugin="MockProvider",
                    entity=entity
                )
                self.event_bus.publish(tick)
                
        return entities