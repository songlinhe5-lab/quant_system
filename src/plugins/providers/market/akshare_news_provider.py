import json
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
        self.watch_list = self.context.config.get("watch_list", [])
        self.poll_interval = self.context.config.get("plugin_configs", {}).get("AKShareNewsProvider", {}).get("interval", 300)
        
        self.client = AKShareClient()
        self.parser = AKShareNewsParser()
        self._running = False
        self.error_count = 0  # 追踪连续错误次数，用于指数退避
        
        self._last_news_timestamps: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}

    async def startup(self):
        logger.info("📡 AKShare 资讯雷达启动，准备跨界抓取情绪信号...")
        self._running = True
        
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="AKShareNewsProvider",
            status=ConnectionStatus.CONNECTED,
            event_id="akshare_news_provider_startup"
        ))
        
        asyncio.create_task(self._polling_loop())

    async def _polling_loop(self):
        while self._running:
            if not self.watch_list:
                # 列表为空时，轻量级休眠等待网关下发任务
                await asyncio.sleep(5)
                continue

            cycle_success = True  # 记录这一轮是否顺利完成

            for symbol in self.watch_list:
                if not self._running:
                    break

                try:
                    # 1. 拿取脏数据
                    raw_df = await self.client.fetch_stock_news_async(symbol)
                    
                    # 如果数据为空或者 DataFrame 为 empty，视为无新数据，直接跳过处理
                    if raw_df is None or (hasattr(raw_df, 'empty') and raw_df.empty):
                        continue

                    # 2. 清洗数据
                    current_sys_time = str(self.context.clock.now)
                    events = self.parser.parse_em_stock_news(symbol, raw_df, current_sys_time)
                    
                    # 3. 去重与推送
                    last_ts = self._last_news_timestamps.get(symbol, 0.0)
                    new_events = [ev for ev in events if ev.timestamp > last_ts]
                    
                    if new_events:
                        self._last_news_timestamps[symbol] = new_events[0].timestamp
                        for ev in new_events:
                            logger.debug(f"📰 [新闻截获] {ev.symbol}: {ev.title}")
                            self.event_bus.publish(ev)  
                            
                except json.JSONDecodeError:
                    # 💡 精准狙击！这是由于接口格式变更抛出的异常。
                    # 注意：我们这里不 break，而是打个 Warning 并继续查下一个股票。
                    # 因为有时候东方财富只是针对个别高频请求的股票报错，其他的可能还能查。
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
        for sym in symbols:
            if sym not in self.watch_list:
                self.watch_list.append(sym)
                self._last_news_timestamps[sym] = 0.0
        return True