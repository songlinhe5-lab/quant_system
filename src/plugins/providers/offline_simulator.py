import asyncio
from datetime import datetime
import logging
import random
import time
from core.component import BaseComponent
from src.core.event_bus import EventBus
from src.core.models import TickEvent, StockEntity

logger = logging.getLogger("OfflineSimulator")

class OfflineSimulatorProvider(BaseComponent):
    # def __init__(self, event_bus: EventBus, context):
    #     self.event_bus = event_bus
    #     self.config = context.config.get("plugin_configs", {}).get("OfflineSimulator", {})
        
    #     self.symbols = self.config.get("symbols", ["HK.00700", "HK.03690"])
    #     self.interval = self.config.get("interval", 1.0) # 每秒产生一个随机 Tick
    #     self.running = False
        
    #     # 初始价格锚点
    #     self.price_map = {
    #         "HK.00700": 519.0,
    #         "HK.03690": 76.85
    #     }
    def on_init(self):
        self.config = self.plugin_config.get("OfflineSimulator", {})
        self.symbols = self.config.get("symbols", ["HK.00700", "HK.03690"])
        self.interval = self.config.get("interval", 1.0)
        self.running = False
        self.price_map = {"HK.00700": 519.0, "HK.03690": 76.85}
        
    async def startup(self):
        self.running = True
        logger.info(f"🎮 离线行情模拟器已点火！测试标的: {self.symbols}")
        asyncio.create_task(self._simulate_engine())

    async def shutdown(self):
        self.running = False
        logger.info("🎮 离线行情模拟器已关闭。")

    async def _simulate_engine(self):
        """模拟布朗运动（随机游走）产生行情"""
        while self.running:
            for symbol in self.symbols:
                # 模拟逻辑：在原价格基础上产生 -0.2% 到 +0.2% 的波动
                last_price = self.price_map.get(symbol, 100.0)
                change_pct = random.uniform(-0.002, 0.002)
                new_price = round(last_price * (1 + change_pct), 3)
                self.price_map[symbol] = new_price
                
                # 随机成交量
                volume = random.randint(100, 5000)
                
                # ==========================================
                # 🌟 修复点：将系统时间转换为标准字符串
                # ==========================================
                raw_time = self.context.now
                
                # 如果你的 clock.now 返回的是 float (时间戳)
                if isinstance(raw_time, (float, int)):
                    formatted_time = datetime.fromtimestamp(raw_time).strftime('%Y-%m-%d %H:%M:%S')
                # 如果你的 clock.now 返回的是 datetime 对象
                else:
                    formatted_time = raw_time.strftime('%Y-%m-%d %H:%M:%S')
                
                # 封装 Tick 抛向总线
                tick = TickEvent(
                    event_id=f"SIM_TICK_{symbol}_{int(time.time()*1000)}",
                    source_plugin="OfflineSim",
                    entity=StockEntity(
                        symbol=symbol,
                        price=new_price,
                        volume=volume,
                        timestamp=formatted_time,
                        engine="OfflineSim"
                    )
                )
                self.event_bus.publish(tick)
                logger.debug(f"🎲 [模拟行情] {symbol}: {new_price} (波动: {change_pct*100:.2f}%)")
            
            await asyncio.sleep(self.interval)