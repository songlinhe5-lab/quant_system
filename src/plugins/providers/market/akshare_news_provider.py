import json
import asyncio
import logging
from pathlib import Path
import time
import os
from datetime import datetime, time as dt_time
import pytz
from typing import Dict, List
from src.core.component import BaseComponent
from src.core.event_bus import EventBus
from src.core.models import NewsEvent, ProviderStatusEvent, ConnectionStatus, SubscribeRequestEvent
from src.plugins.providers.market.parsers.akshare_news_parser import AKShareNewsParser
from src.plugins.providers.market.clients.akshare_news_client import AKShareNewsClient

logger = logging.getLogger("AKShareNewsProvider")

class AKShareNewsProvider(BaseComponent):
    """包工头：组合 Client 与 Parser，带磁盘断电记忆与 24 小时视界阻断"""
    def on_init(self) -> None:
        self.watch_list = self.context.config.get("watch_list", [])
        self.poll_interval = self.context.config.get("plugin_configs", {}).get("AKShareNewsProvider", {}).get("interval", 300)
        
        self.client = AKShareNewsClient()
        self.parser = AKShareNewsParser()
        self._running = False
        self.error_count = 0 
        
        # 🌟 优化：将初始视界从 1 天拉长到 3 天 (259200秒)，包容周末停更期
        self.news_ttl = 3 * 86400
        self._last_news_timestamps: Dict[str, float] = {}
        self.seen_news: Dict[str, float] = {} 
        
        # 🌟 修正：动态定位真正的项目根目录 (向上回退 4 层)
        # 当前位置: src/plugins/providers/market/akshare_news_provider.py
        PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
        self.cache_file = os.path.join(PROJECT_ROOT, "data", "news_state.json")

    # ==========================================
    # 💾 记忆持久化模块 (断电不失忆)
    # ==========================================
    def _load_state(self):
        """开机时从磁盘唤醒海马体"""
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self._last_news_timestamps = data.get("timestamps", {})
                    self.seen_news = data.get("seen_news", {})
                logger.info(f"💾 [资讯雷达] 成功从磁盘恢复新闻记忆！已缓存 {len(self.seen_news)} 条标题。")
            except Exception as e:
                logger.warning(f"⚠️ 读取新闻缓存失败，将重新建立记忆: {e}")

    def _save_state(self):
        """将记忆刻录至磁盘"""
        try:
            os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
            with open(self.cache_file, 'w', encoding='utf-8') as f:
                json.dump({
                    "timestamps": self._last_news_timestamps,
                    "seen_news": self.seen_news
                }, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.debug(f"写入新闻缓存异常: {e}")

    def _clean_seen_cache(self):
        """定期清理超过 24 小时的旧新闻"""
        now = time.time()
        self.seen_news = {title: ts for title, ts in self.seen_news.items() if now - ts < self.news_ttl}
        self._save_state()

    # ==========================================
    # 🚀 生命周期与事件订阅
    # ==========================================
    async def startup(self):
        self._load_state() # 🌟 开机第一件事：恢复记忆
        
        logger.info(f"📡 AKShare 资讯雷达启动 | 巡航周期: {self.poll_interval}s | 时区管制与持久化已开启")
        self._running = True
        
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="AKShareNewsProvider",
            status=ConnectionStatus.CONNECTED,
            timestamp=self.context.now_ts
        ))
        
        asyncio.create_task(self._polling_loop())

    async def shutdown(self):
        self._running = False
        self._save_state() # 🌟 关机前最后件事：保存记忆
        logger.info("🛑 AKShare 资讯雷达已安全下线。")
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="AKShareNewsProvider",
            status=ConnectionStatus.DISCONNECTED,
            timestamp=self.context.now_ts
        ))
        
    async def on_subscribe_request(self, event: SubscribeRequestEvent) -> None:
        if not event.symbols:
            return
        
        now = time.time()
        for sym in event.symbols:
            if sym not in self.watch_list:
                self.watch_list.append(sym)
                
            # 🌟 初次订阅时，锚点设为 3 天前
            if sym not in self._last_news_timestamps:
                self._last_news_timestamps[sym] = now - self.news_ttl

    # ==========================================
    # ⏱️ 时区节律器
    # ==========================================
    def _is_market_open(self, market: str) -> bool:
        if market == "US":
            ny_tz = pytz.timezone('America/New_York')
            ny_time = datetime.now(ny_tz)
            if ny_time.weekday() > 4: return False
            return dt_time(9, 30) <= ny_time.time() <= dt_time(16, 0)
            
        elif market == "HK":
            bj_time = datetime.now()
            if bj_time.weekday() > 4: return False
            return (dt_time(9, 30) <= bj_time.time() <= dt_time(12, 0)) or \
                   (dt_time(13, 0) <= bj_time.time() <= dt_time(16, 0))
        return True

    # ==========================================
    # 📡 核心轮询引擎
    # ==========================================
    async def _polling_loop(self):
        while self._running:
            if not self.watch_list:
                await asyncio.sleep(5)
                continue

            cycle_success = True
            self._clean_seen_cache() 
            current_time = time.time()

            for symbol in self.watch_list:
                if not self._running: break
                    
                market_prefix = symbol.split('.')[0] if '.' in symbol else 'HK'
                if not self._is_market_open(market_prefix):
                    continue

                try:
                    raw_df = await self.client.fetch_stock_news(symbol)
                    if raw_df is None or (hasattr(raw_df, 'empty') and raw_df.empty):
                        continue

                    events = self.parser.parse_em_stock_news(self.context, symbol, raw_df)
                    
                    last_ts = self._last_news_timestamps.get(symbol, current_time - self.news_ttl)
                    new_events = []
                    
                    for ev in events:
                        # 🌟 X光显影：时间戳检查与静默拦截日志
                        if ev.timestamp is None or ev.timestamp <= last_ts:
                            logger.debug(f"🔕 [新闻滤除] 太旧已抛弃 | {ev.symbol:<9} | {ev.title[:20]}...")
                            continue
                            
                        # 拦截网 B：标题强行去重
                        if ev.title in self.seen_news:
                            continue
                            
                        new_events.append(ev)
                        self.seen_news[ev.title] = current_time 
                    
                    if new_events:
                        # 更新最新时间戳
                        self._last_news_timestamps[symbol] = max([e.timestamp for e in new_events])
                        self._save_state() # 🌟 有新新闻就持久化一次
                        
                        for ev in new_events:
                            logger.info(f"🔔 [前线战报] {ev.symbol}: {ev.title}")
                            self.event_bus.publish(ev)  
                            
                except json.JSONDecodeError:
                    logger.warning(f"⚠️ 接口格式异常，跳过获取新闻 ({symbol})")
                    cycle_success = False
                except Exception as e:
                    error_msg = str(e)
                    if "Expecting value" in error_msg:
                        logger.warning(f"⚠️ 触发 AKShare 历史 JSON Bug，降级处理 ({symbol})")
                    else:
                        logger.error(f"❌ 资讯雷达扫描异常 ({symbol}): {e}")
                    cycle_success = False
                
                await asyncio.sleep(1)

            if not self._running: break

            if cycle_success:
                self.error_count = 0
                await asyncio.sleep(self.poll_interval)
            else:
                self.error_count += 1
                backoff_time = min(60 * (2 ** (self.error_count - 1)), 600)
                logger.warning(f"🚨 本轮扫描出现异常，雷达进入退避模式，休眠 {backoff_time} 秒...")
                await asyncio.sleep(backoff_time)