import json
import asyncio
import logging
import time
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
    """包工头：组合 Client 与 Parser，按节奏向总线输送弹药 (含时区管制与标题去重)"""
    def on_init(self) -> None:
        self.watch_list = self.context.config.get("watch_list", [])
        self.poll_interval = self.context.config.get("plugin_configs", {}).get("AKShareNewsProvider", {}).get("interval", 300)
        
        self.client = AKShareNewsClient()
        self.parser = AKShareNewsParser()
        self._running = False
        self.error_count = 0  # 追踪连续错误次数，用于指数退避
        
        # 🌟 强效双重记忆锁：同时记录最后时间戳和已看过的标题
        self._last_news_timestamps: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        self.seen_news: Dict[str, float] = {} 
        self.news_ttl = 86400  # 缓存存活时间：24小时

    async def startup(self):
        logger.info(f"📡 AKShare 资讯雷达启动 | 巡航周期: {self.poll_interval}s | 时区与去重已开启")
        self._running = True
        
        # 订阅事件总线发来的订阅请求
        self.event_bus.subscribe(SubscribeRequestEvent, self.on_subscribe_request)
        
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="AKShareNewsProvider",
            status=ConnectionStatus.CONNECTED,
            timestamp=self.context.now_ts
        ))
        
        asyncio.create_task(self._polling_loop())

    async def shutdown(self):
        self._running = False
        logger.info("🛑 AKShare 资讯雷达已安全下线。")
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="AKShareNewsProvider",
            status=ConnectionStatus.DISCONNECTED,
            timestamp=self.context.now_ts
        ))
        
    async def on_subscribe_request(self, event: SubscribeRequestEvent) -> None:
        if not event.symbols:
            return
        
        logger.info(f"📰 [资讯雷达] 收到网关的新闻监听指令: {event.symbols}")
        for sym in event.symbols:
            if sym not in self.watch_list:
                self.watch_list.append(sym)
                self._last_news_timestamps[sym] = 0.0

    # ==========================================
    # ⏱️ 时区节律器与缓存清理器
    # ==========================================
    def _is_market_open(self, market: str) -> bool:
        """根据前缀判断对应市场是否开盘，防止休市期无效轮询与垃圾新闻"""
        if market == "US":
            ny_tz = pytz.timezone('America/New_York')
            ny_time = datetime.now(ny_tz)
            if ny_time.weekday() > 4: return False
            # 美股交易时间：美东时间 09:30 - 16:00
            return dt_time(9, 30) <= ny_time.time() <= dt_time(16, 0)
            
        elif market == "HK":
            # 港股时区 (与新加坡/北京时间一致)
            bj_time = datetime.now()
            if bj_time.weekday() > 4: return False
            # 涵盖早盘 09:30-12:00 和午盘 13:00-16:00
            return (dt_time(9, 30) <= bj_time.time() <= dt_time(12, 0)) or \
                   (dt_time(13, 0) <= bj_time.time() <= dt_time(16, 0))
        
        return True

    def _clean_seen_cache(self):
        """定期清理超过 24 小时的旧新闻，防止内存溢出"""
        now = time.time()
        self.seen_news = {title: ts for title, ts in self.seen_news.items() if now - ts < self.news_ttl}

    # ==========================================
    # 📡 核心轮询引擎
    # ==========================================
    async def _polling_loop(self):
        while self._running:
            if not self.watch_list:
                # 列表为空时，轻量级休眠等待网关下发任务
                await asyncio.sleep(5)
                continue

            cycle_success = True  # 记录这一轮是否顺利完成
            self._clean_seen_cache() # 循环前大扫除
            current_time = time.time()

            for symbol in self.watch_list:
                if not self._running:
                    break
                    
                # 🌟 核心拦截 1：非交易时间，绝对不抓新闻！
                market_prefix = symbol.split('.')[0] if '.' in symbol else 'HK'
                if not self._is_market_open(market_prefix):
                    continue

                try:
                    # 1. 拿取脏数据
                    raw_df = await self.client.fetch_stock_news(symbol)
                    
                    # 如果数据为空或者 DataFrame 为 empty，视为无新数据，直接跳过处理
                    if raw_df is None or (hasattr(raw_df, 'empty') and raw_df.empty):
                        continue

                    # 2. 清洗数据
                    events = self.parser.parse_em_stock_news(self.context, symbol, raw_df)
                    
                    # 3. 双重去重与推送
                    last_ts = self._last_news_timestamps.get(symbol, 0.0)
                    new_events = []
                    
                    for ev in events:
                        # 拦截网 A：时间戳检查 (只保留比上次抓取更新的新闻)
                        if ev.timestamp is None or ev.timestamp <= last_ts:
                            continue
                            
                        # 🌟 拦截网 B：标题强行去重 (防止 API 返回重复的陈年旧闻但时间戳被恶意刷新)
                        if ev.title in self.seen_news:
                            continue
                            
                        new_events.append(ev)
                        self.seen_news[ev.title] = current_time # 记录到大脑皮层
                    
                    if new_events:
                        # 更新标的的最后推进时间
                        self._last_news_timestamps[symbol] = new_events[0].timestamp
                        for ev in new_events:
                            logger.info(f"🔔 [前线战报] {ev.symbol}: {ev.title}")
                            self.event_bus.publish(ev)  
                            
                except json.JSONDecodeError:
                    # 💡 精准狙击！这是由于接口格式变更抛出的异常。
                    logger.warning(f"⚠️ 接口格式异常，跳过获取新闻 ({symbol})")
                    cycle_success = False
                    
                except Exception as e:
                    # 其他未知网络错误或解析报错
                    error_msg = str(e)
                    if "Expecting value" in error_msg:
                        logger.warning(f"⚠️ 触发 AKShare 历史 JSON Bug，降级处理 ({symbol})")
                    else:
                        logger.error(f"❌ 资讯雷达扫描异常 ({symbol}): {e}")
                    cycle_success = False
                
                # 在两只股票之间，哪怕正常也休眠 1 秒，不要瞬间把对方服务器打满
                await asyncio.sleep(1)

            # --- 轮询周期结束后的调度逻辑 ---
            if not self._running:
                break

            if cycle_success:
                # 如果这一整轮都顺风顺水，重置错误计数器，并进入正常的轮询间隔 (默认 300 秒)
                self.error_count = 0
                await asyncio.sleep(self.poll_interval)
            else:
                # 如果这一轮里有人报错了（不管是 JSON 错误还是超时），启动指数退避防御机制
                self.error_count += 1
                # 阶梯式休眠：60s -> 120s -> 240s，最大休眠 10 分钟 (600s)
                backoff_time = min(60 * (2 ** (self.error_count - 1)), 600)
                logger.warning(f"🚨 本轮扫描出现异常，雷达进入退避模式，休眠 {backoff_time} 秒...")
                await asyncio.sleep(backoff_time)