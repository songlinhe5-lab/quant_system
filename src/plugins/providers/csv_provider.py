import csv
import logging
import asyncio
from typing import List
from datetime import datetime
from pathlib import Path

from core.component import BaseComponent
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import TickEvent, StockEntity

logger = logging.getLogger("CSVProvider")

# 🌟 鸭子类型：摘掉 IProvider 帽，靠 subscribe 方法行天下
class CSVProvider(BaseComponent):
    """
    本地 CSV 历史回放引擎 (IStreamingProvider)。
    在回测模式下，它会接管系统虚拟时钟，并将历史 K 线伪装成 Tick 推入总线。
    """
    def on_init(self):
        my_config = self.plugin_config.get("CSVProvider", {})
        self.file_path = my_config.get("file_path", "data/AAPL_test.csv")
        self.symbol = self.plugin_config.get("symbol", "UNKNOWN")
        self._task = None
        self._is_running = False

    async def startup(self) -> None:
        path = Path(self.file_path)
        if not path.exists():
            logger.error(f"❌ 找不到历史数据文件: {self.file_path}")
            return
        logger.info(f"🟢 CSVProvider 就绪。等待网关下达 [{self.symbol}] 的回放指令。")

    async def shutdown(self) -> None:
        self._is_running = False
        if self._task and not self._task.done():
            self._task.cancel()
        logger.info("⏹️ CSVProvider 已安全停止。")

    # ==========================================
    # 🌟 契约方法：响应网关的订阅请求以启动回放
    # ==========================================
    async def subscribe(self, symbols: List[str]) -> bool:
        if self.symbol in symbols:
            self._is_running = True
            self._task = asyncio.create_task(self._run_backtest())
            logger.info(f"⏪ 收到订阅指令，开始回放 [{self.symbol}] 的历史数据流...")
            return True
        return False

    async def _run_backtest(self):
        count = 0
        try:
            with open(self.file_path, mode='r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    if not self._is_running or self.context.is_halted():
                        break

                    raw_time = row.get("timestamp") or row.get("datetime")
                    if not raw_time:
                        continue
                        
                    current_dt = datetime.strptime(raw_time, "%Y-%m-%d %H:%M:%S")

                    # 拨动虚拟时钟
                    if hasattr(self.context.clock, "set_time"):
                        self.context.clock.set_time(current_dt)

                    price = float(row.get("close") or row.get("price") or 0.0)
                    volume = int(row.get("volume") or 0)
                    
                    # 🌟 时间格式化防线：强转为标准字符串
                    formatted_time = current_dt.strftime('%Y-%m-%d %H:%M:%S')

                    entity = StockEntity(
                        symbol=self.symbol,
                        price=price,
                        volume=volume,
                        timestamp=current_dt.timestamp(), 
                        engine="CSVProvider"
                    )
                    
                    event = TickEvent(
                        event_id=f"CSV_TICK_{self.symbol}_{int(current_dt.timestamp())}_{count}",
                        source_plugin="CSVProvider",
                        entity=entity
                    )
                    
                    self.event_bus.publish(event)
                    count += 1

                    if count % 10000 == 0:
                        logger.info(f"⏳ 回测进度: 已处理 {count} 条数据，当前系统时间 -> {formatted_time}")

                    # 出让控制权，让 AI 和风控有时间处理 Event
                    await self.context.clock.sleep(0)

            logger.info(f"🏁 回放结束！共处理 {count} 条 [{self.symbol}] 数据。")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"❌ 读取 CSV 时发生错误: {e}", exc_info=True)