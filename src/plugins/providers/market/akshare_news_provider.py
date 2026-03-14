import json
import asyncio
import logging
from pathlib import Path
import os
from datetime import datetime, time as dt_time
import random
import pytz
from typing import List
from src.core.component import BaseComponent
from src.core.models import ProviderStatusEvent, ConnectionStatus
from src.plugins.providers.market.parsers.akshare_news_parser import AKShareNewsParser
from src.plugins.providers.market.clients.akshare_news_client import AKShareNewsClient

logger = logging.getLogger("AKShareNewsProvider")

class AKShareNewsProvider(BaseComponent):
    """
    AKShare 中文情报泵 (v5.1 个股精导版)
    移除全局流嗅探，直接针对标的池发起精准新闻索取。
    """
    plugin_id = "AkshareNewsProvider"

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("AkshareNewsProvider", {})
        self.poll_interval = config.get("poll_interval", 60)
        
        self.subscribed_symbols = set()
        self.running = False
        self._polling_task = None
        self.seen_news_hashes: List[str] = [] 
        
        project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
        self.cache_file = os.path.join(project_root, "data", "akshare_news_state.json")
        
        self.client = AKShareNewsClient()
        self.parser = AKShareNewsParser()

    def _load_state(self):
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    self.seen_news_hashes = json.load(f).get("seen_hashes", [])
                logger.info(f"💾 [中文雷达] 已加载 {len(self.seen_news_hashes)} 条历史印记。")
            except Exception: pass

    def _save_state(self):
        try:
            os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
            if len(self.seen_news_hashes) > 2000:
                self.seen_news_hashes = self.seen_news_hashes[-2000:]
            with open(self.cache_file, 'w', encoding='utf-8') as f:
                json.dump({"seen_hashes": self.seen_news_hashes}, f, ensure_ascii=False, indent=2)
        except Exception: pass

    def _is_market_open(self) -> bool:
        bj_tz = pytz.timezone('Asia/Shanghai')
        bj_time = datetime.now(bj_tz)
        if bj_time.weekday() > 4: return False
        return dt_time(8, 30) <= bj_time.time() <= dt_time(18, 0)

    async def startup(self):
        self._load_state()
        self.running = True
        logger.info("📰 AKShare 个股情报泵已挂载...")
        self.event_bus.publish(ProviderStatusEvent(
            provider_name=self.plugin_id, status=ConnectionStatus.CONNECTED, timestamp=self.context.now_ts
        ))

    async def shutdown(self):
        self.running = False
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()
        self._save_state()

    async def subscribe_news(self, symbols: List[str]):
        if not symbols: return
        
        # 🌟 核心修复：精准分流，过滤掉美股与宏观指数 (如 US.^VIX, US.SPY)
        # 东方财富接口不支持这些标的，硬查会导致内部 KeyError: 'code'
        valid_symbols = [s for s in symbols if not s.startswith("US.")]
        if not valid_symbols: return
        
        self.subscribed_symbols.update(symbols)
        if not self._polling_task or self._polling_task.done():
            self._polling_task = asyncio.create_task(self._news_polling_loop())

    # ==========================================
    # ⚙️ 核心嗅探引擎 (按标的遍历)
    # ==========================================
    async def _news_polling_loop(self):
        logger.info("🧵 AKShare 东方财富个股嗅探协程已点火...")
        
        while self.running:
            if not self.subscribed_symbols:
                await asyncio.sleep(10)
                continue

            # 🌟 核心调优：情报源无休市！
            # 如果处于盘中活跃期，采用标准频率 (如60秒)；若在盘外或周末，则降频为 5 倍间隔以保护 API 额度，但绝不关机。
            current_interval = self.poll_interval if self._is_market_open() else self.poll_interval * 5

            has_new_items = False
            for symbol in list(self.subscribed_symbols):
                if not self.running: break
                
                # 🌟 第二道防线 (双重保险)：在发车前做最终核验，如果是美股直接无视，根本不发请求！
                if symbol.startswith("US."):
                    continue
                
                try:
                    # 1. 客户端精导拉取
                    raw_df = await self.client.fetch_stock_news(symbol)
                    
                    # 2. 解析器清洗
                    parsed_events = self.parser.parse_em_stock_news(self.plugin_id, symbol, raw_df, self.context.now_ts)
                    
                    # 3. 排重与分发
                    for ev in parsed_events:
                        content_hash = getattr(ev, "_content_hash", "")
                        
                        if content_hash in self.seen_news_hashes:
                            continue
                        
                        self.seen_news_hashes.append(content_hash)
                        has_new_items = True

                        self.event_bus.publish(ev)
                        # 日志里直接读取 translated_title
                        logger.warning(f"🚨 [中文情报截获] {symbol} | 东财: {ev.translated_title}")
                        
                except Exception as e:
                    # 拦截超时错误，保持静默，不再疯狂刷屏
                    if "timed out" in str(e) or "28" in str(e):
                        logger.debug(f"⏳ [{symbol}] 东财接口响应超时，将在下个周期重试...")
                    else:
                        logger.debug(f"⚠️ 无法获取 {symbol} 的东财情报: {e}")
                
                # 🌟 核心修复：将固定的 2 秒改为 8~15 秒的随机休眠，完美避开反爬！
                jitter = random.uniform(8.0, 15.0)
                await asyncio.sleep(jitter)

            if has_new_items:
                self._save_state()
                
            await asyncio.sleep(current_interval)