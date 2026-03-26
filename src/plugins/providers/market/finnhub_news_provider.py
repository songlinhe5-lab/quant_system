import logging
import asyncio
import aiohttp
import json
import os
from datetime import datetime, timedelta, time as dt_time
from typing import Any, Dict, List, Tuple
from pathlib import Path
import pytz

from src.plugins.utils.entity_recognizer import NewsEntityRecognizer
from src.core.component import BaseComponent
from src.plugins.domain_events import AITokenUsageEvent, NewsEvent
from src.core.models import ProviderStatusEvent, ConnectionStatus
from src.plugins.providers.market.parsers.finnhub_news_parser import FinnhubNewsParser

# 🌟 核心升级：引入全局门面单例 FinnhubClient
from src.plugins.clients.finnhub.finnhub_client import FinnhubClient

logger = logging.getLogger("FinnhubNewsProvider")

# ==========================================
# 🏭 Provider 层：生命周期、记忆与节律编排 (包工头)
# ==========================================
class FinnhubNewsProvider(BaseComponent):
    """
    Finnhub 突发新闻情报泵 (v6.0 门面单例适配版)
    特性：
    1. 彻底废弃独立的 API 客户端，全面接入全局 FinnhubClient。
    2. 免疫 429 报错，底层 REST 引擎全自动令牌桶排队防抖。
    3. 保留大模型翻译独立会话，双通道无缝衔接。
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
        
        # 挂载翻译引擎大模型凭证 (Gemini 优先，DeepSeek 兜底)
        self.gemini_api_key = os.getenv("TRANSLATE_GEMINI_API_KEY", "")
        self.llm_api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.llm_model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.llm_api_url = "https://api.deepseek.com/chat/completions"
        
        project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
        self.cache_file = os.path.join(project_root, "data", "finnhub_news_state.json")
        
        # 🌟 挂载全局单例与 Parser
        self.finnhub_client = FinnhubClient(self.api_key)
        self.parser = FinnhubNewsParser()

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
            logger.info("📰 Finnhub 全局单例架构情报泵已挂载...")
            
            # 确保全局 REST 连接池开启
            await self.finnhub_client.initialize()
            
            self.event_bus.publish(ProviderStatusEvent(
                provider_name=self.plugin_id, status=ConnectionStatus.CONNECTED, timestamp=self.context.now_ts
            ))

    async def shutdown(self):
        self.running = False
        # 1. 优雅销毁后台轮询任务
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()
            try:
                # 必须强行 await 等待协程真正抛出 CancelledError 并执行完 finally 块中的 close()
                # 否则底层的 aiohttp 线程池会被悬空，导致 300 秒超时警告！
                await asyncio.wait_for(self._polling_task, timeout=3.0)
            except asyncio.CancelledError:
                pass
            except asyncio.TimeoutError:
                logger.warning("⚠️ 新闻情报后台协程关闭超时，强行剥离。")
            except Exception as e:
                logger.debug(f"⚠️ 新闻情报后台协程关闭异常: {e}")
                
        # 2. 状态落地
        self._save_state()

        logger.info("✅ Finnhub 新闻情报泵底层资源已彻底释放。")

    async def subscribe_news(self, symbols: List[str]):
        if not self.running:
            return
        
        # 精准过滤掉没有公司新闻的 ETF 和指数
        us_symbols = [
            s for s in symbols 
            if s.startswith("US.") 
            and not s.endswith("SPY") 
            and not s.endswith("QQQ") 
            and "^" not in s
        ]
        
        if not us_symbols: return
        self.subscribed_symbols.update(us_symbols)
        if not self._polling_task or self._polling_task.done():
            self._polling_task = asyncio.create_task(self._news_polling_loop())
            
    # ==========================================
    # 🧠 大模型翻译与情感打分
    # ==========================================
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

        if self.gemini_api_key:
            gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.gemini_api_key}"
            gemini_payload = {
                "contents": [{"parts": [{"text": f"System Instruction: {system_prompt}\n\nContent to translate:\n{text}"}]}],
                "generationConfig": {"temperature": 0.1}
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

        return text
    
    async def _translate_news_item(self, title: str, content: str, session: aiohttp.ClientSession) -> tuple[str, str]:
        # TODO 这里关闭翻译功能，直接返回原文，节省大量 Token！后续可以改成一个独立的翻译工具类，提供按需翻译的接口。
        # 💰 物理断油：彻底关闭翻译功能，节省海量 Output Token！
        # 直接把原汁原味的英文喂给下游的 AI 探员，它们的英文理解力更好！
        return title, content
    
        if not title.strip() and not content.strip(): 
            return title, content
            
        system_prompt = (
            "你是一个专业的金融同传翻译员。请将输入的英文财经新闻翻译成流畅的专业中文。"
            "严格以 JSON 格式返回，必须包含 'title' 和 'content' 两个字符串字段。不要返回任何其他内容或解释。"
        )
        user_text = f"Title: {title}\nContent: {content}"
        timeout = aiohttp.ClientTimeout(total=10)

        if self.gemini_api_key:
            gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.gemini_api_key}"
            gemini_payload = {
                "contents": [{"parts": [{"text": f"System Instruction: {system_prompt}\n\nNews to translate:\n{user_text}"}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json"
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
                                res_json = json.loads(res_text.replace('```json', '').replace('```', '').strip())
                                return res_json.get("title", title), res_json.get("content", content)
            except Exception as e: 
                logger.debug(f"⚠️ Gemini 合并翻译异常: {e}")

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
                        res_text = data["choices"][0]["message"]["content"].strip()
                        res_json = json.loads(res_text.replace('```json', '').replace('```', '').strip())
                        return res_json.get("title", title), res_json.get("content", content)
            except Exception as e: 
                logger.debug(f"⚠️ DeepSeek 合并翻译异常: {e}")
                
        return title, content
    
    # ==========================================
    # 🤖 第一道防线：AI 门卫分块并发审查 (Chunked LLM Bouncer)
    # ==========================================
    async def _ai_relevance_filter(self, symbol: str, raw_news: List[Dict[str, Any]], session: aiohttp.ClientSession, llm_client: Any, chunk_size: int = 5) -> List[Dict[str, Any]]:
        """
        核心分块逻辑：将海量新闻切分为小块，避免大模型“迷失在中间”或输出截断。
        """
        if not raw_news:
            return []
            
        if not self.llm_api_key:
            # 降级防线：如果未配置 AI 门卫，直接使用本地字典硬过滤 (已适配新的异步 Stream)
            return await NewsEntityRecognizer.filter_news_stream(symbol, raw_news, 'headline', 'summary', llm_client, session)

        logger.debug(f"🤖 [AI 门卫] {symbol} 收到 {len(raw_news)} 篇待审新闻，正切分为大小 {chunk_size} 的独立区块并发审查...")

        # 1. 数组切片 (Chunking)
        chunks = [raw_news[i:i + chunk_size] for i in range(0, len(raw_news), chunk_size)]
        
        # 2. 定义内部并发任务
        async def _process_chunk(chunk_data: List[Dict[str, Any]], chunk_idx: int) -> List[Dict[str, Any]]:
            numbered_news = ""
            for i, news in enumerate(chunk_data):
                title = str(news.get('headline', '')).replace('"', "'")
                # 进一步截断摘要至 100 字，极力压缩 Token
                summary = str(news.get('summary', ''))[:100].replace('"', "'")
                numbered_news += f"[{i}] Title: {title} | Summary: {summary}\n"

            system_prompt = (
                "You are a strict financial news filter. Your ONLY job is to prevent 'tag spamming'.\n"
                f"Target Asset: {symbol}\n"
                "Task: Read the following numbered news items. Determine if each item is PRIMARILY and DIRECTLY related to the target asset.\n"
                "REJECT any news that only mentions the asset in passing, or focuses on its competitors/unrelated crypto.\n"
                "Output STRICTLY in JSON format:\n"
                "{\"relevant_indices\": [0, 2, 5]} (Only include indices of highly relevant news. Return [] if none.)"
            )

            headers = {"Authorization": f"Bearer {self.llm_api_key}", "Content-Type": "application/json"}
            payload = {
                "model": self.llm_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": numbered_news}
                ],
                "temperature": 0.0,
                "response_format": {"type": "json_object"}
            }
            
            try:
                # 使用较短的超时时间，防止卡死
                async with session.post("https://api.deepseek.com/chat/completions", headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        res_text = data["choices"][0]["message"]["content"].strip()
                        res_json = json.loads(res_text.replace('```json', '').replace('```', '').strip())
                        
                        valid_indices = res_json.get("relevant_indices", [])
                        # 根据 AI 返回的序号，提取本区块内的高质量新闻
                        return [chunk_data[i] for i in valid_indices if i < len(chunk_data)]
                    else:
                        logger.warning(f"⚠️ 门卫区块 {chunk_idx} 审查失败 (Status: {resp.status})，触发降级...")
            except Exception as e:
                logger.debug(f"⚠️ 门卫区块 {chunk_idx} 网络异常: {e}，触发降级...")
                
            # 🌟 物理降级防线：API 请求失败时，正确 await 新的异步实体识别过滤
            return await NewsEntityRecognizer.filter_news_stream(symbol, chunk_data, 'headline', 'summary', llm_client, session)

        # 3. asyncio.gather 并发执行所有切片任务
        tasks = [_process_chunk(chunk, idx) for idx, chunk in enumerate(chunks)]
        chunk_results = await asyncio.gather(*tasks, return_exceptions=True)

        # 4. 汇总拼装战利品
        final_clean_news = []
        for res in chunk_results:
            if isinstance(res, list):
                final_clean_news.extend(res)

        discarded = len(raw_news) - len(final_clean_news)
        if discarded > 0:
            logger.info(f"🛡️ [AI 门卫分块审查] {symbol} 共拦截 {discarded} 篇不相关/蹭热度的垃圾新闻。剩余 {len(final_clean_news)} 篇高纯度干货。")

        return final_clean_news

    # ==========================================
    # ⚙️ 核心嗅探引擎 (剥离 REST 请求，纯净路由)
    # ==========================================
    async def _news_polling_loop(self):
        logger.info("🧵 Finnhub 新闻嗅探后台协程已点火...")
        
        # 仅保留用于大模型翻译请求的专有 Session
        async with aiohttp.ClientSession() as llm_session:
            while self.running:
                # 提取系统大模型客户端（传给过滤器备用）
                llm_client = None
                if hasattr(self.context, 'llm_clients'):
                    # 优先用快而便宜的模型，例如 deepseek-chat 或 gemini-flash
                    llm_client = self.context.llm_clients.get("deepseek") or self.context.llm_clients.get("gemini")

                if not self.subscribed_symbols:
                    await asyncio.sleep(10)
                    continue

                current_interval = self.poll_interval if self._is_market_open() else self.poll_interval * 5

                now = datetime.now()
                # 🌟 API 请求层：只拉取昨天和今天的数据，覆盖跨天的情况
                start_date = (now - timedelta(days=1)).strftime('%Y-%m-%d')
                end_date = now.strftime('%Y-%m-%d')
                
                # 🌟 核心防线：计算 12 小时（43200 秒）前的物理时间戳底线
                twelve_hours_ago_ts = int(now.timestamp()) - 43200
                
                has_new_items = False

                for symbol in list(self.subscribed_symbols):
                    if not self.running: break
                    try:
                        finnhub_sym = symbol.split(".")[-1]
                        # 🌟 核心替换：直接呼叫全局 REST 引擎拉取数据！自带防封与限流缓冲。
                        raw_data = await self.finnhub_client.rest.get_company_news(finnhub_sym, start_date, end_date)
                        
                        # ==================================================
                        # 🚨 核心修复：排重逻辑绝对前置，堵住 Token 燃烧黑洞！
                        # ==================================================
                        new_raw_data = []
                        for item in raw_data:
                            # 1. 物理时间切割：直接抛弃 12 小时前的新闻 (Finnhub 时间戳字段为 datetime)
                            news_ts = int(item.get('datetime', 0))
                            if news_ts < twelve_hours_ago_ts:
                                continue
                            
                            news_id = str(item.get('id', ''))
                            if news_id and news_id in self.seen_news_ids:
                                continue
                            # 无论后续是否被 AI 拦截，先标记为已阅，杜绝下次循环重复审查！
                            self.seen_news_ids.append(news_id)
                            new_raw_data.append(item)
                            has_new_items = True
                            
                        if not new_raw_data:
                            # 没有新新闻，直接跳过本轮，免去后续所有的物理提纯和大模型算力消耗
                            await asyncio.sleep(1.5)
                            continue
                        
                        # ==================================================
                        # 🌟 构建双重防线拦截网
                        # ==================================================
                        # 1. 物理极速提纯 (JIT 智能过滤器，0 成本拦截纯噪音)
                        pre_clean_data = await NewsEntityRecognizer.filter_news_stream(
                            symbol=symbol,
                            raw_news=raw_data,
                            title_key='headline',  # Finnhub 返回的标题叫 headline
                            summary_key='summary', # Finnhub 返回的摘要叫 summary
                            llm_client=llm_client,
                            session=llm_session
                        )  
                        
                        # TODO 这里可以考虑增加一个本地的关键词黑名单过滤，作为物理提纯的第一道防线，进一步减轻 AI 门卫的压力！例如直接丢弃标题和摘要中包含 "earnings miss", "lawsuit", "SEC investigation" 等明显利空但与公司核心业务无关的新闻。
                        # 💰 物理断油：直接把物理清洗后的数据当作最终数据，绕过大模型门卫！
                        clean_data = pre_clean_data
                        # # 2. AI 门卫深度审查 (二次排雷语义解析，杜绝蹭热度)
                        # clean_data = await self._ai_relevance_filter(
                        #     symbol=symbol, 
                        #     raw_news=pre_clean_data, 
                        #     session=llm_session,
                        #     llm_client=llm_client,
                        #     chunk_size=5
                        # )
                                                
                        # 🌟 补充诊断功能：透明化展示防线放行了哪些新闻
                        if clean_data:
                            # 提取标题并限制显示数量，防止日志刷屏
                            survived_titles = [str(n.get('headline', '')).replace('\n', ' ') for n in clean_data][:5]
                            if len(clean_data) > 5:
                                survived_titles.append(f"...等共 {len(clean_data)} 篇")
                            logger.debug(f"📰 [高纯度干货预览] {symbol} AI门卫放行清单: {survived_titles}")
                        
                        # 2. 通过 Parser 洗出干净的事件列表
                        parsed_events = self.parser.parse_news(self.plugin_id, symbol, clean_data, self.context.now_ts)
                        
                        # 3. Provider 执行排重与发布
                        for ev in parsed_events:
                            
                            # 高效合并翻译：传给独立的大模型 Session
                            trans_title, trans_content = await self._translate_news_item(ev.title, ev.content, llm_session)
                            if trans_title and trans_title != ev.title:
                                ev.translated_title = f"🇨🇳 [汉化] {trans_title}"
                                ev.translated_content = trans_content
                            
                            self.event_bus.publish(ev)
                            
                            pub_time_str = datetime.fromtimestamp(ev.published_ts).strftime('%m-%d %H:%M')
                            logger.info(f"🚨 [英文情报截获] {ev.symbol} [{pub_time_str}] | {ev.source}: {getattr(ev, 'translated_title', ev.title)}")
                            # 🌟 方案三：翻译节流阀！每翻译并推送完一条新闻，强制让事件循环挂起 1 秒。
                            # 彻底杜绝 DeepSeek/Gemini 因瞬间并发过高而导致的拒绝服务 (429/Timeout)。
                            await asyncio.sleep(1.0)
                    except Exception as e:
                        # 🌟 底层 429 已经被单例防线拦截并排队处理。
                        # 若抛到此处，多为真断网或极端异常，轻量化抓取异常即可
                        logger.debug(f"❌ 截获 {symbol} 英文情报失败: {e}")
                        
                    # 避免对 Finnhub 门面发动饱和攻击，给 Tool 调用预留喘息 Token
                    await asyncio.sleep(1.5) 
                
                if has_new_items:
                    self._save_state()
                    
                await asyncio.sleep(current_interval)