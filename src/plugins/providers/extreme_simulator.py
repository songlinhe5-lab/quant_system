import asyncio
import logging
import random
import time
from datetime import datetime
from typing import List

from src.core.models import TickEvent, StockEntity
from src.core.component import BaseComponent  # 🌟 引入刚建好的底层细胞基座

logger = logging.getLogger("ExtremeSimulator")

class ExtremeSimulatorProvider(BaseComponent):
    """
    鸭子类型: IStreamingProvider
    极端行情模拟器，专用于风控压力测试与 AI 极端状态推理验证。
    """
    
    # 🌟 绝美重构：用 on_init 替代 __init__
    def on_init(self) -> None:
        self.interval = 0.5  # 0.5秒一个Tick，加速时间线
        self.running = False
        self._task: asyncio.Task | None = None  # 用于安全回收协程

        # 初始状态与剧本分配
        self.state = {
            "HK.00700": {"price": 500.0, "scenario": "FLASH_CRASH"},      # 腾讯：闪电崩盘
            "HK.03690": {"price": 100.0, "scenario": "VOLUME_SURGE"},     # 美团：平地旱地拔葱
            "HK.09988": {"price": 80.0,  "scenario": "V_SHAPE_REVERSAL"}  # 阿里：深V诱空反转
        }
        self.tick_count = 0

    async def startup(self) -> None:
        # 启动时保持静默，等待网关唤醒
        logger.info("🌪️ 极端行情模拟器已挂载，处于休眠状态，等待网关订阅唤醒...")

    async def shutdown(self) -> None:
        self.running = False
        if self._task and not self._task.done():
            self._task.cancel()
        logger.info("🌪️ 极端行情模拟器已安全关闭，风暴平息。")

    # ==========================================
    # 🌟 契约方法：响应网关的订阅请求以点火
    # ==========================================
    async def subscribe(self, symbols: List[str]) -> bool:
        # 找出被订阅且有剧本的标的
        self.active_symbols = [sym for sym in symbols if sym in self.state]
        
        if not self.active_symbols:
            logger.warning("🌪️ 订阅列表中没有匹配剧本的标的，模拟器继续休眠。")
            return True

        self.running = True
        logger.warning(f"🌪️ 收到网关指令 {self.active_symbols}，极端行情引擎正式点火！请系好安全带！")
        self._task = asyncio.create_task(self._simulate_engine())
        return True
    
    async def unsubscribe(self, symbols: List[str]) -> bool:
        # 取消订阅后，如果没有活跃标的了，就停机
        self.active_symbols = [sym for sym in self.active_symbols if sym not in symbols]
        if not self.active_symbols:
            self.running = False
            if self._task and not self._task.done():
                self._task.cancel()
            logger.info("🌪️ 所有剧本标的已取消订阅，极端行情引擎进入休眠。")
        else:
            logger.info(f"🌪️ 取消订阅 {symbols}，剩余活跃标的: {self.active_symbols}")
        return True

    async def _simulate_engine(self):
        try:
            while self.running:
                # 兼容系统级别的熔断器
                if self.context.is_halted():
                    await asyncio.sleep(self.interval)
                    continue

                self.tick_count += 1
                
                for symbol in self.active_symbols:
                    data = self.state[symbol]
                    scenario = data["scenario"]
                    current_price = data["price"]
                    volume = random.randint(100, 1000) # 默认正常成交量
                    
                    # ========================================================
                    # 剧本 1：腾讯 (HK.00700) - 闪电崩盘 (Flash Crash)
                    # ========================================================
                    if scenario == "FLASH_CRASH":
                        if 10 <= self.tick_count < 30:
                            drop = random.uniform(0.002, 0.005)
                            current_price *= (1 - drop)
                            volume = random.randint(10000, 50000)
                            if self.tick_count == 10:
                                logger.error(f"🚨🚨 [{symbol}] 突发重大利空！机构夺门而出，闪电崩盘开始！")
                        else:
                            current_price *= (1 + random.uniform(-0.001, 0.001))

                    # ========================================================
                    # 剧本 2：美团 (HK.03690) - 平地起爆 (Volume Surge)
                    # ========================================================
                    elif scenario == "VOLUME_SURGE":
                        if 20 <= self.tick_count < 40:
                            pump = random.uniform(0.003, 0.006)
                            current_price *= (1 + pump)
                            volume = random.randint(30000, 80000)
                            if self.tick_count == 20:
                                logger.warning(f"🚀🚀 [{symbol}] 监测到主力巨量扫单！火箭发射！")
                        else:
                            current_price *= (1 + random.uniform(-0.001, 0.001))

                    # ========================================================
                    # 剧本 3：阿里 (HK.09988) - 深 V 反转 (V-Shape Reversal)
                    # ========================================================
                    elif scenario == "V_SHAPE_REVERSAL":
                        if 15 <= self.tick_count < 30:
                            current_price *= (1 - random.uniform(0.004, 0.007))
                            volume = random.randint(5000, 20000)
                            if self.tick_count == 15:
                                logger.warning(f"📉 [{symbol}] 遭遇恶意砸盘，技术面破位！")
                        elif 30 <= self.tick_count < 50:
                            current_price *= (1 + random.uniform(0.006, 0.012))
                            volume = random.randint(50000, 100000)
                            if self.tick_count == 30:
                                logger.warning(f"📈 [{symbol}] 探底成功！巨量资金入场，深 V 暴力反弹！")
                        else:
                            current_price *= (1 + random.uniform(-0.001, 0.001))

                    # 更新字典状态
                    new_price = round(current_price, 2)
                    self.state[symbol]["price"] = new_price

                    # 🌟 修复点：严格的时间转换层
                    raw_time = self.context.now
                    if isinstance(raw_time, (float, int)):
                        formatted_time = datetime.fromtimestamp(raw_time).strftime('%Y-%m-%d %H:%M:%S')
                    else:
                        formatted_time = raw_time.strftime('%Y-%m-%d %H:%M:%S')

                    # 🌟 修复点：构造带有正确 timestamp 和 engine 的标准实体
                    entity = StockEntity(
                        symbol=symbol, 
                        price=new_price, 
                        volume=volume, 
                        timestamp=formatted_time, 
                        engine="ExtremeSim"
                    )

                    # 封装 Tick 抛向系统总线
                    tick = TickEvent(
                        event_id=f"EXTREME_{symbol}_{int(time.time()*1000)}",
                        source_plugin="ExtremeSimulator",
                        entity=entity
                    )
                    self.event_bus.publish(tick)
                
                # 出让控制权并休眠
                await self.context.clock.sleep(self.interval)

        except asyncio.CancelledError:
            pass # 优雅退出
        except Exception as e:
            logger.error(f"❌ 极端行情模拟引擎发生故障: {e}", exc_info=True)