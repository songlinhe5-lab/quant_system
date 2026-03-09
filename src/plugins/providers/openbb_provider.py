import logging
import os
import asyncio
from typing import List, Dict, Any
from core.component import BaseComponent
from openbb import obb

from src.core.event_bus import EventBus
from .openbb_router import ProviderRouter

logger = logging.getLogger("OpenBBProvider")

# 🌟 鸭子类型：一身兼挑 IHistoricalProvider 与 INewsProvider 两大约束
class OpenBBProvider(BaseComponent):
    """
    OpenBB 宏观数据瑞士军刀。
    负责在策略冷启动时拉取历史 K 线，以及低频抓取市场宏观新闻。
    """
    def on_init(self):
        self._inject_keys()
        self.router = ProviderRouter()

    def _inject_keys(self):
        keys = ["FMP", "POLYGON", "ALPHAVANTAGE", "NASDAQ", "AKSHARE"]
        for k in keys:
            v = os.getenv(f"OPENBB_{k}_API_KEY")
            if v:
                os.environ[f"{k.lower()}_api_key"] = v
                os.environ[f"OPENBB_{k}_API_KEY"] = v

    async def startup(self):
        logger.info("🟢 Multi-Tier OpenBB Provider 已就绪 (历史与新闻双引擎)")

    async def shutdown(self): 
        logger.info("🛑 OpenBB Provider 已下线")

    # ==========================================
    # 🌟 契约 1：IHistoricalProvider (响应拉取历史请求)
    # ==========================================
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:
        logger.info(f"⏳ [OpenBB] 尝试拉取 {symbol} 的历史数据...")
        stack = self.router.get_priority_stack(symbol, endpoint="historical")
        
        for provider in stack:
            try:
                # 放入独立线程防止阻塞
                res = await asyncio.to_thread(
                    obb.equity.price.historical, 
                    symbol=symbol, 
                    provider=provider
                )
                if not res or not res.results:
                    continue
                
                # 提取数据并转化为 List[Dict] (这里仅做示意，需根据实际返回模型解析)
                raw_data = [item.model_dump() for item in res.results]
                
                # 截取最新的 limit 根数据并进行字段映射...
                # clean_records = self._format_records(raw_data[-limit:])
                # return clean_records
                return raw_data[-limit:]

            except Exception as e:
                logger.warning(f"⚠️ [OpenBB-{provider}] 抓取 {symbol} 历史失败: {str(e)[:100]}")
                self.router.mark_fail(provider)
                
        return []

    # ==========================================
    # 🌟 契约 2：INewsProvider (响应新闻抓取指令)
    # ==========================================
    async def subscribe_news(self, symbols: List[str]) -> bool:
        logger.info(f"📰 [OpenBB] 启动轮询新闻抓取: {symbols}")
        # 这里你可以启动一个类似 AKShareNewsProvider 的轮询协程
        # 或者仅仅返回 True 表示接受接管，把具体的抓取逻辑放在专门的任务里
        return True