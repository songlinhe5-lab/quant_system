import gc
import json
import asyncio
import logging
from pathlib import Path
import os
from datetime import datetime, time as dt_time
import random
import aiohttp
import pandas as pd
import pytz
from typing import Any, Dict, List, cast
from src.plugins.utils.entity_recognizer import NewsEntityRecognizer
from src.core.component import BaseComponent
from src.core.models import ProviderStatusEvent, ConnectionStatus
from src.plugins.providers.market.parsers.akshare_news_parser import AKShareNewsParser
from src.plugins.clients.akshare_client import AKShareClient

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
        
        self.client = AKShareClient()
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
        
        async with aiohttp.ClientSession() as llm_session:
            while self.running:
                # 获取系统级大模型客户端，供实体风控防线使用
                llm_client = None
                if hasattr(self.context, 'llm_clients'):
                    llm_client = self.context.llm_clients.get("deepseek") or self.context.llm_clients.get("gemini")

                if not self.subscribed_symbols:
                    await asyncio.sleep(10)
                    continue

                # 🌟 核心调优：情报源无休市！
                # 如果处于盘中活跃期，采用标准频率 (如60秒)；若在盘外或周末，则降频为 5 倍间隔以保护 API 额度，但绝不关机。
                # 🌟 情报源无休市！盘中活跃期用标准频率，盘外降频保护 API 额度
                current_interval = self.poll_interval if self._is_market_open() else self.poll_interval * 5
                has_new_items = False

                for symbol in list(self.subscribed_symbols):
                    if not self.running: break
                
                    # 🌟 第二道防线 (双重保险)：在发车前做最终核验，如果是美股直接无视，根本不发请求！
                    if symbol.startswith("US."):
                        continue
                
                    try:
                        # 1. 客户端精导拉取
                        raw_data = await self.client.fetch_stock_news(symbol)
                        
                        # 🛡️ 防御：完美避开 DataFrame 的 __bool__ 判空陷阱
                        if raw_data is None or (hasattr(raw_data, 'empty') and raw_data.empty) or len(raw_data) == 0:
                            # 🛡️ 内存防御：安全释放
                            if raw_data is not None:
                                del raw_data
                            await asyncio.sleep(1.0)
                            continue
                        
                        # ==================================================
                        # 🌟 核心防线：实体识别极速物理拦截
                        # ==================================================
                        # 🛡️ 格式适配与类型断言：安全转换为 List[Dict]，并强行镇压 Pylance 报错
                        _raw_list = raw_data.to_dict('records') if hasattr(raw_data, 'to_dict') else (raw_data if isinstance(raw_data, list) else [])
                        raw_news_list = cast(List[Dict[str, Any]], _raw_list)
                        
                        # ==================================================
                        # 🌟 核心防线：实体识别极速物理拦截
                        # ==================================================
                        # 🛡️ 格式适配与类型断言：安全转换为 List[Dict]，并强行镇压 Pylance 报错
                        _raw_list = raw_data.to_dict('records') if hasattr(raw_data, 'to_dict') else (raw_data if isinstance(raw_data, list) else [])
                        raw_news_list = cast(List[Dict[str, Any]], _raw_list)

                        # ==================================================
                        # 🚨 核心修复：排重逻辑绝对前置，杜绝重复的物理过滤与解析！
                        # ==================================================
                        new_raw_news_list = []
                        for item in raw_news_list:
                            # 构建简易唯一哈希 (组合标的+标题)
                            title = str(item.get('title', '')).strip()
                            content_hash = f"{symbol}_{title}" 
                            if content_hash in self.seen_news_hashes:
                                continue
                            self.seen_news_hashes.append(content_hash)
                            new_raw_news_list.append(item)
                            has_new_items = True
                            
                        if not new_raw_news_list:
                            # 🛡️ 短路防御：全是旧新闻，直接跳过本轮，防止空 DataFrame 引发 KeyError
                            del raw_news_list
                            del _raw_list
                            del raw_data
                            jitter = random.uniform(8.0, 15.0)
                            await asyncio.sleep(jitter)
                            continue
                        
                        pre_clean_data = await NewsEntityRecognizer.filter_news_stream(
                            symbol=symbol,
                            raw_news=raw_news_list,
                            title_key='title',  # 注意：AKShare 获取的字段名可能是 title 而不是 headline
                            summary_key='content', 
                            llm_client=llm_client,
                            session=llm_session
                        )
                        
                        # 🌟 透明化审计日志：查看大网捞到了什么干货
                        if not pre_clean_data:                            
                            # 🛡️ 终极防御短路：全部是噪音被拦截，直接跳过，防止空 DataFrame 引发 KeyError
                            del raw_news_list
                            del _raw_list
                            del raw_data
                            continue
                            
                        survived_titles = [str(n.get('title', ''))[:30] for n in pre_clean_data][:3]
                        if len(pre_clean_data) > 3: 
                            survived_titles.append(f"...等共 {len(pre_clean_data)} 篇")
                        logger.debug(f"📰 [中文干货放行] {symbol}: {survived_titles}")
                            
                        # 🛡️ 格式重组：安全组装回 DataFrame 以满足 Parser 契约
                        clean_df = pd.DataFrame(pre_clean_data)
                        
                        # 2. 解析器清洗
                        parsed_events = self.parser.parse_em_stock_news(self.plugin_id, symbol, clean_df, self.context.now_ts)
                        
                        # 3. 排重与分发
                        for ev in parsed_events:
                            self.event_bus.publish(ev)
                            
                            # 安全获取标题（兼容是否有 translated_title 属性的情况）
                            display_title = getattr(ev, 'translated_title', ev.title)
                            logger.warning(f"🚨 [中文情报截获] {symbol} | 东财: {display_title}")
                            
                        # 🛡️ 内存泄漏防御核心：完成业务流后，显式断开占用大内存对象的引用
                        del clean_df
                        del pre_clean_data
                        del raw_news_list
                        del _raw_list
                        del raw_data
                            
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
                                # 🛡️ 在单次循环周期结束处，强制触发垃圾回收，清扫循环内部产生的游离内存碎片
                gc.collect()
                await asyncio.sleep(current_interval)