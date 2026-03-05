import logging
import os
import asyncio
import time
from datetime import datetime
from typing import List, Dict, Any, Optional
from openbb import obb

from src.core.event_bus import EventBus
from src.core.models import TickEvent, StockEntity
from src.core.ports import IProvider
from .openbb_router import ProviderRouter

logger = logging.getLogger("openbb_provider")

class OpenBBProvider(IProvider):
    def __init__(self, event_bus: EventBus, context):
        self.event_bus = event_bus
        self.context = context
        # 初始化时就强制加载环境变量
        self._inject_keys()
        self.router = ProviderRouter()

    def _inject_keys(self):
        """强制注入环境变量，确保 OpenBB 插件能识别"""
        keys = ["FMP", "POLYGON", "ALPHAVANTAGE", "NASDAQ", "AKSHARE"]
        for k in keys:
            v = os.getenv(f"OPENBB_{k}_API_KEY")
            if v:
                os.environ[f"{k.lower()}_api_key"] = v # 兼容小写
                os.environ[f"OPENBB_{k}_API_KEY"] = v # 兼容大写前缀

    async def startup(self):
        logger.info("🚀 Multi-Tier OpenBB Provider 已就绪 (策略 A 已激活)")

    async def fetch_details(self, symbols: List[str]) -> List[StockEntity]:
        """仅用于获取实时快照 (Tick 驱动)"""
        entities = []
        for symbol in symbols:
            # 🚨 明确告诉路由器，我要的是 quote (实时报价) 栈
            stack = self.router.get_priority_stack(symbol, endpoint="quote")
            success = False

            for provider in stack:
                try:
                    res = await asyncio.to_thread(
                        obb.equity.price.quote, symbol=symbol, provider=provider # type: ignore
                    )
                    
                    if not res or not res.results: continue
                    
                    data = res.results[0].model_dump()
                    price = float(data.get("last_price") or data.get("price") or data.get("close") or 0.0)
                    volume = int(data.get("volume") or 0)
                    
                    if price <= 0: continue

                    entity = StockEntity(
                        symbol=symbol, price=round(price, 2), volume=volume, timestamp=datetime.now()
                    )

                    self.event_bus.publish(TickEvent(
                        event_id=f"OBB_{symbol}_{int(time.time())}",
                        source_plugin=f"OBB-{provider}",
                        entity=entity
                    ))
                    entities.append(entity)
                    logger.info(f"📊 [{provider:10}] {symbol:8} | 价: {price:8.2f} | 量: {volume}")
                    success = True
                    break 

                except Exception as e:
                    err_msg = str(e)
                    if any(c in err_msg for c in ["402", "429", "Unauthorized", "Access Denied"]):
                        self.router.mark_fail(provider)
                    continue 

        return entities

    # 未来你可以轻松扩展这个方法来获取 K 线数据喂给 AI
    async def fetch_history(self, symbol: str, days: int = 30):
        stack = self.router.get_priority_stack(symbol, endpoint="historical")
        # 这里就可以从容地遍历 Polygon -> Alpha_Vantage 了...

    async def fetch_universe(self, filters: Dict[str, Any]) -> List[str]: return []
    async def shutdown(self): logger.info("🛑 OpenBB Provider 关闭")