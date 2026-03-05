import logging
import asyncio
import yfinance as yf
from datetime import datetime
from typing import List

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import TickEvent, StockEntity
from src.core.ports import IProvider

logger = logging.getLogger("yfinance_provider")

class YFinanceProvider(IProvider):
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context

    async def startup(self) -> None:
        logger.info("🌐 YFinance (雅虎财经) 数据源已就绪。")

    async def shutdown(self) -> None:
        logger.info("🌐 YFinance 数据源已安全卸载。")

    async def fetch_details(self, watch_list: List[str]) -> None:
        """
        核心逻辑：拉取外部行情数据。
        
        【架构说明】：
        yfinance 库底层的网络请求是同步阻塞的。如果在 async def 中直接调用，
        网络延迟会直接卡死整个事件总线的运转！
        因此，此处使用了 asyncio.to_thread，完美地将同步的爬虫操作“扔”进
        后台线程池中执行，绝不阻塞主循环。
        """
        if not watch_list:
            return

        for symbol in watch_list:
            try:
                # 🛡️ 架构核心：用 to_thread 将阻塞的网络请求扔进异步线程池
                def fetch_data():
                    ticker = yf.Ticker(symbol)
                    # 获取当天的最新 1 分钟级 K 线快照
                    return ticker.history(period="1d", interval="1m")
                    
                data = await asyncio.to_thread(fetch_data)
                
                if data.empty:
                    logger.warning(f"⚠️ [YFinance] 未获取到 {symbol} 的最新行情 (可能是休市或代码错误)")
                    continue
                
                # 获取表格的最后一行 (最新一帧的价格和成交量)
                latest = data.iloc[-1]
                price = float(latest['Close'])
                volume = int(latest['Volume'])
                
                entity = StockEntity(
                    symbol=symbol,
                    price=price,
                    volume=volume,
                    timestamp=self.context.clock.now
                )
                
                # 打包成 TickEvent 抛入微内核总线
                self.event_bus.publish(TickEvent(
                    event_id=f"YF_{symbol}_{int(datetime.now().timestamp())}",
                    source_plugin="YFinanceProvider",
                    entity=entity
                ))
                
                logger.info(f"📡 [雅虎行情] {symbol} | 最新价: {price:.2f} | 分钟级交易量: {volume}")
                
            except Exception as e:
                logger.error(f"❌ [YFinance] 获取 {symbol} 行情失败: {e}")