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
                    is_crypto = "-USD" in symbol or symbol in ["BTC", "ETH"]
                    
                    if is_crypto:
                        # 走 Crypto 专属端点 (FMP 和 YFinance 通常都支持)
                        res = await asyncio.to_thread(
                            obb.crypto.price.historical, symbol=symbol, provider=provider # type: ignore
                        )
                        if not res or not res.results: 
                            continue
                        
                        # 🔪 切取最后一条数据作为最新行情
                        latest_data = res.results[-1].model_dump()
                        price = float(latest_data.get("close") or 0.0)
                        volume = int(latest_data.get("volume") or 0)
                    else:
                        # 走原来的 Equity 股票端点
                        res = await asyncio.to_thread(
                            obb.equity.price.quote, symbol=symbol, provider=provider # type: ignore
                        )
                        if not res or not res.results: 
                            continue
                        
                        data = res.results[0].model_dump()
                        price = float(data.get("last_price") or data.get("price") or data.get("close") or 0.0)
                        volume = int(data.get("volume") or 0)
                    
                    if price <= 0: continue

                    # -----------------------------------------
                    # 🚧 TODO: [Phase 5.2] 接入 FutuOpenD 实时行情网关
                    # 当前 OpenBB (YFinance/FMP) 仅作为早期架构验证和未来的 Tier 3 兜底。
                    # 未来这里的逻辑将重构为：
                    # 1. 检查标的如果属于 US/HK/CN，优先调用 futu_provider 获取 WebSocket 缓存的最新 Tick。
                    # 2. 如果 futu_provider 连接断开 (Gateway 崩溃)，触发异常。
                    # 3. 异常被捕获后，按当前逻辑平滑降级到 OpenBB(FMP -> YFinance)。
                    # -----------------------------------------
                    
                    # 临时保持当前的 OpenBB 获取逻辑...
                    entity = StockEntity(
                        symbol=symbol, 
                        price=round(price, 2), 
                        volume=volume, 
                        timestamp=self.context.clock.now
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
                    # 🚨 新增：打印详细的错误现场，精准定位是哪个标的、哪个源、报了什么错
                    # 取前 200 个字符，防止某些 API 返回一整堆冗长的 HTML 错误页面把屏幕刷屏
                    logger.warning(f"⚠️ [{provider:10}] 抓取 {symbol:8} 失败 | 原因: {err_msg[:200]}")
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