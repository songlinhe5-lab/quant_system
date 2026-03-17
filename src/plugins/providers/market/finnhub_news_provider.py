import logging
import asyncio
import aiohttp
import json
import os
from datetime import datetime, timedelta, time as dt_time
from typing import List, Tuple
from pathlib import Path
import pytz

from src.plugins.providers.market.clients.finnhub_news_client import FinnhubNewsClient
from src.plugins.providers.market.parsers.finnhub_news_parser import FinnhubNewsParser
from src.core.component import BaseComponent
from src.plugins.domain_events import AITokenUsageEvent, NewsEvent
from src.core.models import ProviderStatusEvent, ConnectionStatus

logger = logging.getLogger("FinnhubNewsProvider")

# ==========================================
# 🏭 Provider 层：生命周期、记忆与节律编排 (包工头)
# ==========================================
class FinnhubNewsProvider(BaseComponent):
    """
    Finnhub 突发新闻情报泵 (v5.0 三层架构分离版)
    """
    plugin_id = "FinnhubNewsProvider"

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("FinnhubNewsProvider", {})
        self.api_key = os.getenv("FINNHUB_API_KEY", "")
        self.poll_interval = config.get("poll_interval", 60) 
        
        self.subscribed_symbols = set()
        self.running = False
        self._polling_task = None
        self.seen_news_ids: List[str] = []
        
        # 🌟 挂载翻译引擎大模型凭证 (Gemini 优先，DeepSeek 兜底)
        self.gemini_api_key = os.getenv("TRANSLATE_GEMINI_API_KEY", "")
        self.llm_api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.llm_api_url = "https://api.deepseek.com/chat/completions"
        
        project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
        self.cache_file = os.path.join(project_root, "data", "finnhub_news_state.json")
        
        # 实例化下属组件
        self.client = FinnhubNewsClient(self.api_key)
        self.parser = FinnhubNewsParser()

    # (持久化与生命周期逻辑保持不变)
    def _load_state(self):
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    self.seen_news_ids = json.load(f).get("seen_ids", [])
                logger.info(f"💾 [英文雷达] 已加载 {len(self.seen_news_ids)} 条历史新闻 ID。")
            except Exception: pass

    def _save_state(self):
        try:
            os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
            if len(self.seen_news_ids) > 2000:
                self.seen_news_ids = self.seen_news_ids[-2000:]
            with open(self.cache_file, 'w', encoding='utf-8') as f:
                json.dump({"seen_ids": self.seen_news_ids}, f, ensure_ascii=False, indent=2)
        except Exception: pass

    def _is_market_open(self) -> bool:
        ny_tz = pytz.timezone('America/New_York')
        ny_time = datetime.now(ny_tz)
        if ny_time.weekday() > 4: return False
        return dt_time(7, 0) <= ny_time.time() <= dt_time(20, 0)

    async def startup(self):
        self._load_state()
        self.running = True
        if not self.api_key or self.api_key == "demo" or self.api_key.strip() == "":
            self.running = False
            logger.error("🚨 [配置拦截] FinnhubNews 未检测到有效的 api_key！已切断此情报泵的动力，停止抓取。")
        else:
            self.running = True
            logger.info("📰 Finnhub 三层架构情报泵已挂载...")
            self.event_bus.publish(ProviderStatusEvent(
                provider_name=self.plugin_id, status=ConnectionStatus.CONNECTED, timestamp=self.context.now_ts
            ))

    async def shutdown(self):
        self.running = False
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()
        self._save_state()
        logger.info("📰 Finnhub 新闻情报泵已断开。")

    async def subscribe_news(self, symbols: List[str]):
        # 🌟 核心修复：如果组件处于熔断离线状态，拒绝接收网关分发的任务
        if not self.running:
            return
        
        # 🌟 核心修复：精准过滤掉没有公司新闻的 ETF 和指数 (如 SPY, QQQ, ^VIX)
        us_symbols = [
            s for s in symbols 
            if s.startswith("US.") 
            and not s.endswith("SPY") 
            and not s.endswith("QQQ") 
            and "^" not in s
        ]
        
        us_symbols = [s for s in symbols if s.startswith("US.")]
        if not us_symbols: return
        self.subscribed_symbols.update(us_symbols)
        if not self._polling_task or self._polling_task.done():
            self._polling_task = asyncio.create_task(self._news_polling_loop())
            
    # 🌟 核心跃迁：赋予 LLM 情感打分能力！
    async def _translate_and_score_news(self, title: str, content: str, session: aiohttp.ClientSession) -> Tuple[str, str, float]:
        if not title.strip() and not content.strip(): 
            return title, content, 0.0
            
        system_prompt = (
            "你是一个专业的金融同传翻译员与量化情感分析师。\n"
            "请将输入的英文财经新闻翻译成流畅的专业中文，并评估其对该股票的短期多空影响。\n"
            "严格以 JSON 格式返回，必须包含以下三个字段：\n"
            "1. 'title': 翻译后的标题\n"
            "2. 'content': 翻译后的正文\n"
            "3. 'sentiment_score': 浮点数，范围从 -1.0 (极度利空) 到 1.0 (极度利好)，0.0 为中性。\n"
            "不要返回任何其他内容或解释。"
        )
        user_text = f"Title: {title}\nContent: {content}"
        timeout = aiohttp.ClientTimeout(total=10)

        if self.gemini_api_key:
            # 🌟 核心改进：支持指定模型名称，比如 gemini-3.1-flash-lite
            gemini_model = self.context.config.get("plugin_configs", {}).get("FinnhubNewsProvider", {}).get("gemini_model", "gemini-3.1-flash-lite")
            gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={self.gemini_api_key}"
            gemini_payload = {
                "contents": [{"parts": [{"text": f"System Instruction: {system_prompt}\n\nNews to process:\n{user_text}"}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}
            }
            try:
                async with session.post(gemini_url, json=gemini_payload, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                                                # 🌟 核心捕获：记录 Gemini Token 消耗
                        usage = data.get("usageMetadata", {})
                        prompt_tokens = usage.get("promptTokenCount", 0)
                        completion_tokens = usage.get("candidatesTokenCount", 0)
                        if prompt_tokens > 0 or completion_tokens > 0:
                            self.event_bus.publish(AITokenUsageEvent(
                                timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                                model_name=gemini_model, prompt_tokens=prompt_tokens,
                                completion_tokens=completion_tokens, total_tokens=usage.get("totalTokenCount", prompt_tokens+completion_tokens)
                            ))
                            
                        candidates = data.get("candidates", [])
                        if candidates:
                            res_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                            if res_text:
                                res_json = json.loads(res_text.replace('```json', '').replace('```', '').strip())
                                return res_json.get("title", title), res_json.get("content", content), float(res_json.get("sentiment_score", 0.0))
            except Exception as e: 
                logger.debug(f"⚠️ Gemini 情感融合异常: {e}")

        if self.llm_api_key:
            headers = {"Authorization": f"Bearer {self.llm_api_key}", "Content-Type": "application/json"}
            ds_payload = {
                "model": "deepseek-chat",
                "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_text}],
                "temperature": 0.1,
                "response_format": {"type": "json_object"} 
            }
            try:
                async with session.post(self.llm_api_url, headers=headers, json=ds_payload, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        
                        # 🌟 核心捕获：记录兜底模型 DeepSeek 的 Token 消耗
                        usage = data.get("usage", {})
                        prompt_tokens = usage.get("prompt_tokens", 0)
                        completion_tokens = usage.get("completion_tokens", 0)
                        if prompt_tokens > 0 or completion_tokens > 0:
                            self.event_bus.publish(AITokenUsageEvent(
                                timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                                model_name="deepseek-chat", prompt_tokens=prompt_tokens,
                                completion_tokens=completion_tokens, total_tokens=prompt_tokens+completion_tokens
                            ))
                            
                        res_text = data["choices"][0]["message"]["content"].strip()
                        res_json = json.loads(res_text.replace('```json', '').replace('```', '').strip())
                        return res_json.get("title", title), res_json.get("content", content), float(res_json.get("sentiment_score", 0.0))
            except Exception as e: 
                logger.debug(f"⚠️ DeepSeek 情感融合异常: {e}")
                
        return title, content, 0.0
    
    async def _translate_to_chinese(self, text: str, session: aiohttp.ClientSession) -> str:
        """异步调用大模型进行极速神经汉化 (Gemini -> DeepSeek 降级模式)"""
        if not text.strip():
            return text
            
        system_prompt = "你是一个专业的金融同传翻译员。请将以下英文财经新闻标题或摘要翻译成流畅的中文。只返回中文翻译结果，不要任何解释。"
        timeout = aiohttp.ClientTimeout(total=8)

        # ----------------------------------------------------
        # 优先通道：Gemini 翻译 (快且额度高)
        # ----------------------------------------------------
        if self.gemini_api_key:
            gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.gemini_api_key}"
            gemini_payload = {
                "contents": [{
                    "parts": [{"text": f"System Instruction: {system_prompt}\n\nContent to translate:\n{text}"}]
                }],
                "generationConfig": {
                    "temperature": 0.1
                }
            }
            try:
                async with session.post(gemini_url, json=gemini_payload, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        candidates = data.get("candidates", [])
                        if candidates:
                            res_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                            if res_text:
                                return res_text.strip()
                    else:
                        logger.debug(f"⚠️ Gemini 翻译响应异常 (状态码: {resp.status})，触发降级保护...")
            except Exception as e:
                logger.debug(f"⚠️ Gemini 翻译网络断链 ({type(e).__name__})，触发降级保护...")

        # ----------------------------------------------------
        # 兜底通道：DeepSeek 翻译
        # ----------------------------------------------------
        if self.llm_api_key:
            headers = {"Authorization": f"Bearer {self.llm_api_key}", "Content-Type": "application/json"}
            ds_payload = {
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text}
                ],
                "temperature": 0.1
            }
            try:
                async with session.post(self.llm_api_url, headers=headers, json=ds_payload, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data["choices"][0]["message"]["content"].strip()
                    else:
                        logger.debug(f"⚠️ DeepSeek 兜底翻译失败 (状态码: {resp.status})")
            except Exception as e:
                logger.debug(f"⚠️ DeepSeek 翻译断链，回退至纯文本：{e}")

        # ----------------------------------------------------
        # 终极防线：双通道失败，返回原生英文
        # ----------------------------------------------------
        return text
    
    # 🌟 核心优化：标题与正文打包一次性调用 API，并强制返回 JSON
    async def _translate_news_item(self, title: str, content: str, session: aiohttp.ClientSession) -> tuple[str, str]:
        if not title.strip() and not content.strip(): 
            return title, content
            
        system_prompt = (
            "你是一个专业的金融同传翻译员。请将输入的英文财经新闻翻译成流畅的专业中文。"
            "严格以 JSON 格式返回，必须包含 'title' 和 'content' 两个字符串字段。不要返回任何其他内容或解释。"
        )
        user_text = f"Title: {title}\nContent: {content}"
        timeout = aiohttp.ClientTimeout(total=10)

        # 1. 优先使用 Gemini (原生 JSON 支持)
        if self.gemini_api_key:
            gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.gemini_api_key}"
            gemini_payload = {
                "contents": [{"parts": [{"text": f"System Instruction: {system_prompt}\n\nNews to translate:\n{user_text}"}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json" # 强制返回 JSON 对象
                }
            }
            try:
                async with session.post(gemini_url, json=gemini_payload, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        candidates = data.get("candidates", [])
                        if candidates:
                            res_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                            if res_text:
                                # 兼容性清洗，去除可能的 markdown block
                                res_json = json.loads(res_text.replace('```json', '').replace('```', '').strip())
                                return res_json.get("title", title), res_json.get("content", content)
            except Exception as e: 
                logger.debug(f"⚠️ Gemini 合并翻译异常: {e}")

        # 2. 备用链路 DeepSeek (原生 JSON 支持)
        if self.llm_api_key:
            headers = {"Authorization": f"Bearer {self.llm_api_key}", "Content-Type": "application/json"}
            ds_payload = {
                "model": "deepseek-chat",
                "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_text}],
                "temperature": 0.1,
                "response_format": {"type": "json_object"} # 强制返回 JSON 对象
            }
            try:
                async with session.post(self.llm_api_url, headers=headers, json=ds_payload, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        res_text = data["choices"][0]["message"]["content"].strip()
                        res_json = json.loads(res_text.replace('```json', '').replace('```', '').strip())
                        return res_json.get("title", title), res_json.get("content", content)
            except Exception as e: 
                logger.debug(f"⚠️ DeepSeek 合并翻译异常: {e}")
                
        return title, content

    # ==========================================
    # ⚙️ 核心嗅探引擎 (调用 Client -> 传给 Parser -> 分发 Event)
    # ==========================================
    async def _news_polling_loop(self):
        logger.info("🧵 Finnhub 新闻嗅探后台协程已点火...")
        
        async with aiohttp.ClientSession() as session:
            while self.running:
                if not self.subscribed_symbols:
                    await asyncio.sleep(10)
                    continue

                # 🌟 核心调优：情报源无休市！
                # 如果处于盘中活跃期，采用标准频率 (如60秒)；若在盘外或周末，则降频为 5 倍间隔以保护 API 额度，但绝不关机。
                current_interval = self.poll_interval if self._is_market_open() else self.poll_interval * 5

                now = datetime.now()
                # 🌟 智能回溯窗口：周一回溯3天(覆盖周末)，平时平时只回溯1天(最近24小时)
                days_back = 3 if now.weekday() == 0 else 1
                start_date = (now - timedelta(days=days_back)).strftime('%Y-%m-%d')
                end_date = now.strftime('%Y-%m-%d')
                has_new_items = False

                for symbol in list(self.subscribed_symbols):
                    if not self.running: break
                    try:
                        # 1. 通过 Client 获取脏数据
                        raw_data = await self.client.fetch_company_news(session, symbol, start_date, end_date)
                        
                        # 2. 通过 Parser 洗出干净的事件列表
                        parsed_events = self.parser.parse_news(self.plugin_id, symbol, raw_data, self.context.now_ts)
                        
                        # 3. Provider 执行排重与发布
                        for ev in parsed_events:
                            news_id = getattr(ev, "_raw_news_id", "")
                            if news_id in self.seen_news_ids:
                                continue
                            
                            self.seen_news_ids.append(news_id)
                            has_new_items = True
                            
                            # 🌟 高效合并翻译：一次 API 请求，JSON 解析分离标题与正文
                            trans_title, trans_content = await self._translate_news_item(ev.title, ev.content, session)
                            if trans_title and trans_title != ev.title:
                                ev.translated_title = f"🇨🇳 [汉化] {trans_title}"
                                ev.translated_content = trans_content
                            
                            self.event_bus.publish(ev)
                            
                            # 🌟 优化：终端日志显示中文，Event 原属性保留英文
                            pub_time_str = datetime.fromtimestamp(ev.published_ts).strftime('%m-%d %H:%M')
                            logger.info(f"🚨 [英文情报截获] {ev.symbol} [{pub_time_str}] | {ev.source}: {getattr(ev, 'translated_title', ev.title)}")

                    except ConnectionRefusedError:
                        logger.warning("⏳ [英文雷达] 触发 Finnhub 限流，退避 30 秒...")
                        await asyncio.sleep(30)
                        break 
                    except Exception as e:
                        logger.debug(f"❌ 截获 {symbol} 英文情报失败: {e}")
                        
                    await asyncio.sleep(1.5) 
                
                if has_new_items:
                    self._save_state()
                    
                await asyncio.sleep(current_interval)