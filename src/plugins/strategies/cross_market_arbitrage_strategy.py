import logging
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Dict, Any

from src.core.component import BaseComponent
from src.core.models import TickEvent, SignalEvent, ActionType

logger = logging.getLogger("CrossMarketArbitrage")

class CrossMarketArbitrageStrategy(BaseComponent):
    """
    🌍 跨市场联动套利策略 (Cross-Market Arbitrage Strategy)
    职责：
    1. 捕捉 TradFi 与 Crypto 之间的 Lead-Lag (领涨滞后) 效应。
    2. 周末 48 小时不间断累积 Crypto (如 BTC) 的势能。
    3. 周一美股盘前，若势能达标，自动生成 COIN/MSTR 等强关联标的的高置信度买入信号。
    """
    plugin_id = "CrossMarketArbitrageStrategy"

    def on_init(self) -> None:
        self.crypto_momentum = 0.0
        self.last_btc_price = 0.0
        self._running = False
        self._radar_task = None

    async def startup(self) -> None:
        self._running = True
        self.event_bus.subscribe(TickEvent, self.on_tick)
        
        if not self._radar_task or self._radar_task.done():
            self._radar_task = asyncio.create_task(self._weekend_radar_loop())
            
        logger.info("🌍 [Phase 5] 跨市场联动套利策略引擎已点火！已开始收集加密市场势能。")

    async def shutdown(self) -> None:
        self.event_bus.unsubscribe(TickEvent, self.on_tick)
        self._running = False
        if self._radar_task and not self._radar_task.done():
            self._radar_task.cancel()
        logger.info("🌍 跨市场套利引擎已下线。")

    async def on_tick(self, event: TickEvent):
        """静默吸收周末的 BTC Tick 变动"""
        if event.entity.symbol == "CRYPTO.BTC":
            current_price = event.entity.price
            if self.last_btc_price > 0:
                change = (current_price - self.last_btc_price) / self.last_btc_price
                self.crypto_momentum += change
            self.last_btc_price = current_price

    async def _weekend_radar_loop(self):
        """后台势能研判与周一狙击"""
        while self._running:
            try:
                # 统一使用美东时间 (EST) 判定开盘
                tz_ny = timezone(timedelta(hours=-5)) 
                now = datetime.now(tz_ny)

                # 判定条件：如果是周一 (0) 且处于美股盘前 (08:30 - 09:00)
                if now.weekday() == 0 and 8 <= now.hour < 9:
                    # 触发阈值：BTC 周末纯资金净流入涨幅超过 5%
                    if self.crypto_momentum > 0.05: 
                        logger.warning(f"🚀 [跨市场套利] 侦测到 Crypto 周末资金净流入激增 (累积动量: {self.crypto_momentum*100:.2f}%)！")
                        
                        # 狙击美股强关联标的
                        arbitrage_targets = ["US.COIN", "US.MSTR"]
                        for sym in arbitrage_targets:
                            sig = SignalEvent(
                                timestamp=self.context.now_ts,
                                source_plugin=self.plugin_id,
                                symbol=sym,
                                action=ActionType.BUY,
                                suggested_quantity=0, # 交给 KellySizer 去算
                                confidence_score=92.0, # 给予极高置信度
                                rationale=f"Crypto 周末领先指标发酵，BTC 净流入达 {self.crypto_momentum*100:.2f}%，套利引擎判定存在强劲的补涨势能。",
                                price=0.0,
                                order_type="MARKET",
                                algo_name="SOR" # 🌟 调用我们之前写的微观杀手来 0 滑点建仓
                            )
                            self.event_bus.publish(sig)
                            logger.info(f"🎯 已向总线发射 {sym} 降维打击套利信号！")

                        # 重置势能，防止周一盘内重复触发
                        self.crypto_momentum = 0.0

                # 到了周二，重置上周末累积的所有噪音动量
                if now.weekday() == 1:
                    self.crypto_momentum = 0.0

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"跨市场套利循环异常: {e}")
                
            await asyncio.sleep(1800) # 每半小时检查一次即可