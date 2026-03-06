import asyncio
import logging
import random
import time
from src.core.event_bus import EventBus
from src.core.models import TickEvent, StockEntity

logger = logging.getLogger("ExtremeSimulator")

class ExtremeSimulatorProvider:
    def __init__(self, event_bus: EventBus, context):
        self.event_bus = event_bus
        self.interval = 0.5  # 🌟 0.5秒一个Tick，加速时间线，方便我们快速看结果
        self.running = False

        # 初始状态与剧本分配
        self.state = {
            "HK.00700": {"price": 500.0, "scenario": "FLASH_CRASH"},     # 腾讯：闪电崩盘
            "HK.03690": {"price": 100.0, "scenario": "VOLUME_SURGE"},    # 美团：平地旱地拔葱
            "HK.09988": {"price": 80.0,  "scenario": "V_SHAPE_REVERSAL"} # 阿里：深V诱空反转
        }

        self.tick_count = 0

    async def startup(self):
        self.running = True
        logger.info("🌪️ 极端行情模拟器已点火！请系好安全带，准备迎接市场风暴！")
        asyncio.create_task(self._simulate_engine())

    async def shutdown(self):
        self.running = False
        logger.info("🌪️ 极端行情模拟器已关闭。")

    async def _simulate_engine(self):
        while self.running:
            self.tick_count += 1
            
            for symbol, data in self.state.items():
                scenario = data["scenario"]
                current_price = data["price"]
                volume = random.randint(100, 1000) # 默认正常成交量
                
                # ========================================================
                # 剧本 1：腾讯 (HK.00700) - 闪电崩盘 (Flash Crash)
                # 场景：突然遭遇重大利空，抛盘涌出，没有承接
                # ========================================================
                if scenario == "FLASH_CRASH":
                    if 10 <= self.tick_count < 30:
                        # 暴跌阶段：每次 Tick 稳定下跌 0.2% - 0.5%
                        drop = random.uniform(0.002, 0.005)
                        current_price *= (1 - drop)
                        volume = random.randint(10000, 50000) # 恐慌盘巨量释放
                        if self.tick_count == 10:
                            logger.warning(f"🚨🚨 [{symbol}] 突发重大利空！机构夺门而出，闪电崩盘开始！")
                    else:
                        current_price *= (1 + random.uniform(-0.001, 0.001)) # 正常震荡

                # ========================================================
                # 剧本 2：美团 (HK.03690) - 平地起爆 (Volume Surge)
                # 场景：长期横盘后，突发利好，机构大单扫货
                # ========================================================
                elif scenario == "VOLUME_SURGE":
                    if 20 <= self.tick_count < 40:
                        # 拉升阶段：大单连续向上扫货
                        pump = random.uniform(0.003, 0.006)
                        current_price *= (1 + pump)
                        volume = random.randint(30000, 80000) # 主力抢筹巨量
                        if self.tick_count == 20:
                            logger.warning(f"🚀🚀 [{symbol}] 监测到主力巨量扫单！火箭发射！")
                    else:
                        current_price *= (1 + random.uniform(-0.001, 0.001))

                # ========================================================
                # 剧本 3：阿里 (HK.09988) - 深 V 反转 (V-Shape Reversal)
                # 场景：先恶意砸盘诱空，然后迅速爆拉完成血洗
                # ========================================================
                elif scenario == "V_SHAPE_REVERSAL":
                    if 15 <= self.tick_count < 30:
                        # 第一阶段：恶意砸盘
                        current_price *= (1 - random.uniform(0.004, 0.007))
                        volume = random.randint(5000, 20000)
                        if self.tick_count == 15:
                            logger.warning(f"📉 [{symbol}] 遭遇恶意砸盘，技术面破位！")
                    elif 30 <= self.tick_count < 50:
                        # 第二阶段：探底暴拉
                        current_price *= (1 + random.uniform(0.006, 0.012)) # 拉升力度大于砸盘
                        volume = random.randint(50000, 100000) # 底部爆量
                        if self.tick_count == 30:
                            logger.warning(f"📈 [{symbol}] 探底成功！巨量资金入场，深 V 暴力反弹！")
                    else:
                        current_price *= (1 + random.uniform(-0.001, 0.001))

                # 更新字典状态，保留两位小数
                new_price = round(current_price, 2)
                self.state[symbol]["price"] = new_price

                # 封装 Tick 抛向系统总线
                tick = TickEvent(
                    event_id=f"EXTREME_{symbol}_{int(time.time()*1000)}",
                    source_plugin="ExtremeSim",
                    entity=StockEntity(symbol=symbol, price=new_price, volume=volume)
                )
                self.event_bus.publish(tick)
            
            await asyncio.sleep(self.interval)