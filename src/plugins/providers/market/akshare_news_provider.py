import json

import akshare as ak
import asyncio
import akshare as ak
import asyncio
import logging
from typing import Dict, List
from src.core.component import BaseComponent
from src.core.event_bus import EventBus
from src.core.models import NewsEvent, ProviderStatusEvent, ConnectionStatus
from src.plugins.providers.parsers.akshare_news_parser import AKShareNewsParser
from src.plugins.providers.clients.akshare_client import AKShareClient

logger = logging.getLogger("AKShareNewsProvider")

class AKShareNewsProvider(BaseComponent):
    """包工头：组合 Client 与 Parser，按节奏向总线输送弹药"""
    def on_init(self) -> None:
        # 可以从 config 动态获取订阅列表和轮询间隔
        self.watch_list = self.context.config.get("watch_list", [])
        self.poll_interval = self.context.config.get("plugin_configs", {}).get("AKShareNewsProvider", {}).get("interval", 300)
        
        self.client = AKShareClient()
        self.parser = AKShareNewsParser()
        self._running = False
        
        # 记录上一条新闻的时间戳，防止将同一条新闻重复推给 AI
        self._last_news_timestamps: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}

    async def startup(self):
        logger.info("📡 AKShare 资讯雷达启动，准备跨界抓取情绪信号...")
        self._running = True
        
        # 广播健康状态
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="AKShareNewsProvider",
            status=ConnectionStatus.CONNECTED,
            event_id="akshare_news_provider_startup"
        ))
        
        # 启动后台静默守护协程
        asyncio.create_task(self._polling_loop())

    async def _polling_loop(self):
        while self._running:
            try:
                for symbol in self.watch_list:
                    # 1. 让 Client 去拿脏数据 (完全不阻塞主循环)
                    raw_df = await self.client.fetch_stock_news_async(symbol)
                    
                    # 2. 让 Parser 洗净数据
                    current_sys_time = str(self.context.clock.now)
                    events = self.parser.parse_em_stock_news(symbol, raw_df, current_sys_time)
                    
                    # 3. 去重与推送
                    last_ts = self._last_news_timestamps.get(symbol, 0.0)
                    new_events = [ev for ev in events if ev.timestamp > last_ts]
                    
                    if new_events:
                        # 更新时间戳锚点 (取这批最新新闻的时间)
                        self._last_news_timestamps[symbol] = new_events[0].timestamp
                        
                        # 将增量新闻推入总线
                        for ev in new_events:
                            logger.debug(f"📰 [新闻截获] {ev.symbol}: {ev.title}")
                            self.event_bus.publish(ev)  
                            
                self.error_count = 0 # 成功则重置错误计数
                
            except json.JSONDecodeError:
                # 捕获到 Expecting value 错误，说明被封 IP 了
                self.error_count += 1
                backoff_time = min(300 * (2 ** self.error_count), 3600) # 阶梯式休眠：5分 -> 10分 -> 20分，最大休眠 1 小时
                logger.warning(f"🚨 触发反爬限制，AKShare 雷达进入冷却避险模式，休眠 {backoff_time} 秒...")
                await asyncio.sleep(backoff_time)
                break # 如果被封IP了，就直接跳出当前这一轮股票遍历，一起休眠
            except Exception as e:
                logger.error(f"⚠️ 资讯雷达扫描异常 ({symbol}): {e}")
                # 🛡️ 极客防御：就算其他代码报错，也强制暂停 10 秒，绝对不能死循环锁死 CPU
                await asyncio.sleep(10)
                
        # ✅ 所有股票巡检完毕，进入正常周期的休眠
            await asyncio.sleep(self.poll_interval)

    async def shutdown(self):
        self._running = False
        logger.info("📡 AKShare 资讯雷达已下线。")
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="AKShareNewsProvider",
            status=ConnectionStatus.DISCONNECTED,
            event_id="akshare_news_provider_shutdown"
        ))
        
    async def subscribe_news(self, symbols: List[str]) -> bool:
        logger.info(f"📰 [资讯雷达] 收到网关的新闻监听指令: {symbols}")
        # 将新标的加入监听池，并去重
        for sym in symbols:
            if sym not in self.watch_list:
                self.watch_list.append(sym)
                self._last_news_timestamps[sym] = 0.0 # 初始化时间戳
        return True
    