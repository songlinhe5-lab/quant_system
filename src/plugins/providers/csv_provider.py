import csv
import logging
import asyncio
from typing import List, Dict, Any
from datetime import datetime
from pathlib import Path

from src.core.ports import IProvider
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import TickEvent, StockEntity

logger = logging.getLogger("csv_provider")

class CSVProvider(IProvider):
    def __init__(self, event_bus: EventBus, context: SystemContext, **kwargs):
        self.event_bus = event_bus
        self.context = context
        
        # 🌟 正确的配置读取姿势：从全局上下文的 config 中定向获取本插件的配置
        plugin_configs = self.context.config.get("plugin_configs", {})
        my_config = plugin_configs.get("CSVProvider", {})
        
        # 从配置中读取数据文件路径和关联的标的
        # 例如: file_path="data/AAPL_2025.csv", symbol="AAPL"
        self.file_path = my_config.get("file_path", "data/AAPL_test.csv")
        self.symbol = my_config.get("symbol", "UNKNOWN")
        
        self._task: asyncio.Task | None = None
        self._is_running = False

    async def startup(self) -> None:
        """启动插件：开启后台回测数据读取任务"""
        path = Path(self.file_path)
        if not path.exists():
            logger.error(f"❌ 找不到历史数据文件: {self.file_path}")
            return
            
        self._is_running = True
        # 启动后台任务狂奔
        self._task = asyncio.create_task(self._run_backtest())
        logger.info(f"⏪ CSVProvider 启动！准备回放 [{self.symbol}] 的历史数据: {self.file_path}")

    async def shutdown(self) -> None:
        """安全关闭插件"""
        self._is_running = False
        if self._task and not self._task.done():
            self._task.cancel()
            logger.info("⏹️ CSVProvider 已停止。")
            
    async def fetch_universe(self, filters: Dict[str, Any]) -> List[str]: return []
            
    async def fetch_details(self, watch_list: list) -> list:
        """
        [接口兼容] 
        CSVProvider 属于 Push 模式，数据已在 _run_backtest 协程中自动推送。
        保留此方法仅为了兼容 main.py 主循环的“鸭子类型”检查。
        """
        return []

    async def _run_backtest(self):
        """核心回测循环：读数据 -> 拨动时钟 -> 发事件"""
        count = 0
        try:
            with open(self.file_path, mode='r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    if not self._is_running or self.context.is_halted():
                        break

                    # 1. 解析时间戳 (假设 CSV 里有一列叫 timestamp 或 datetime)
                    # 格式假设为: 2025-01-01 09:30:00
                    raw_time = row.get("timestamp") or row.get("datetime")
                    if not raw_time:
                        continue
                        
                    current_dt = datetime.strptime(raw_time, "%Y-%m-%d %H:%M:%S")

                    # ---------------------------------------------------------
                    # 🚨 核心魔法：拨动全局虚拟时钟！
                    # 从这一刻起，系统里所有的插件都会认为“现在”就是 current_dt
                    if hasattr(self.context.clock, "set_time"):
                        self.context.clock.set_time(current_dt)
                    # ---------------------------------------------------------

                    # 2. 解析价格和成交量 (兼容常见的列名)
                    price = float(row.get("close") or row.get("price") or 0.0)
                    volume = int(row.get("volume") or 0)

                    # 3. 构造实体并发布事件
                    entity = StockEntity(
                        symbol=self.symbol,
                        price=price,
                        volume=volume,
                        timestamp=self.context.clock.now
                    )
                    
                    event = TickEvent(
                        # 使用虚拟时钟的时间戳来生成 ID，完美防漏！
                        event_id=f"CSV_TICK_{self.symbol}_{int(self.context.clock.now.timestamp())}_{count}",
                        source_plugin="CSVProvider",
                        entity=entity  # 👈 换成单数的 entity
                    )
                    
                    self.event_bus.publish(event)
                    count += 1

                    # 4. 进度汇报 (每处理 10000 根 K 线打印一次，避免日志刷屏拖慢速度)
                    if count % 10000 == 0:
                        logger.info(f"⏳ 回测进度: 已处理 {count} 条数据，当前系统时间 -> {self.context.clock.now}")

                    # 5. 出让控制权：必须有这一步，否则其他接收事件的插件（策略、风控）没机会执行！
                    await self.context.clock.sleep(0)

            logger.info(f"🏁 回放结束！共处理 {count} 条 [{self.symbol}] 的历史数据。")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"❌ 读取 CSV 时发生严重错误: {e}", exc_info=True)