import logging
import json
import os
import asyncio
import aiohttp
import re  # 🌟 核心新增：正则库，用于英文单词边界匹配
from typing import List, Dict, Any, Optional

logger = logging.getLogger("EntityRecognizer")

class NewsEntityRecognizer:
    """
    📰 全局新闻实体识别与 JIT 自动学习引擎
    特点：
    1. 懒加载：只有遇到 JSON 中没有的股票，才会去请求大模型。
    2. 物理过滤：使用大模型生成的关键字进行极速字符串匹配，0 成本过滤海量新闻。
    """
    
    CACHE_FILE = "data/entity_aliases.json"
    _knowledge_base: Optional[Dict[str, List[str]]] = None
    _lock = asyncio.Lock()

    @classmethod
    def _load_kb(cls) -> Dict[str, List[str]]:
        """读取本地 JSON 缓存"""
        if cls._knowledge_base is not None:
            return cls._knowledge_base
            
        if os.path.exists(cls.CACHE_FILE):
            try:
                with open(cls.CACHE_FILE, 'r', encoding='utf-8') as f:
                    cls._knowledge_base = json.load(f)
            except Exception as e:
                logger.error(f"读取实体别名库失败: {e}")
                cls._knowledge_base = {}
        else:
            cls._knowledge_base = {}
            
        return cls._knowledge_base if cls._knowledge_base is not None else {}

    @classmethod
    def _save_kb(cls):
        """将最新的认知字典落盘保存"""
        if cls._knowledge_base is None: return
        try:
            os.makedirs(os.path.dirname(cls.CACHE_FILE), exist_ok=True)
            with open(cls.CACHE_FILE, 'w', encoding='utf-8') as f:
                json.dump(cls._knowledge_base, f, ensure_ascii=False, indent=4)
        except Exception as e:
            logger.error(f"保存实体别名库失败: {e}")

    @classmethod
    def _normalize_symbol(cls, symbol: str) -> str:
        """剥离市场前缀 (US.NVDA -> NVDA)"""
        return symbol.upper().replace("US.", "").replace("HK.", "").strip()

    @classmethod
    async def _ensure_keywords(cls, symbol: str, llm_client: Any, session: aiohttp.ClientSession) -> List[str]:
        """
        🧠 核心规则 1：获取关键字。如果有缓存直接返回，没有则调用大模型学习并存入 JSON。
        """
        clean_sym = cls._normalize_symbol(symbol)
        kb = cls._load_kb()
        
        # 【规则 1 & 2】: 如果本地缓存里有这只股票，且关键字不为空，直接极速返回
        if clean_sym in kb and len(kb[clean_sym]) > 0:
            return kb[clean_sym]
            
        # 否则，进入 JIT 大模型学习流程 (加锁防止多协程并发重复学习)
        async with cls._lock:
            # 获取锁后再检查一次，防止其他协程刚学完
            if clean_sym in kb and len(kb[clean_sym]) > 0:
                return kb[clean_sym]
                
            logger.info(f"🧠 [实体认知] 发现未知标的 {clean_sym}，正在呼叫大模型请求新闻过滤关键字...")
            
            # 🌟 核心修改 1：重写 Prompt，套上紧箍咒，严禁大模型发散思维！
            sys_prompt = (
                "你是一个严谨的金融数据风控专家。任务：为股票提取用于新闻精确过滤的【严格专有名词】。\n"
                "必须且只能包含：股票代码、公司中英文全称/简称、知名创始人名字、最具代表性的独有品牌名。\n"
                "🚨【致命禁忌】：绝不能包含任何泛行业词汇、技术名词或通用概念！\n"
                "错误示范：绝对不要输出 'AI', '芯片', 'GPU', '自动驾驶', '大模型', '手机', '电商', '机器人', '半导体'。\n"
                "正确示范 AAPL：{\"keywords\": [\"APPLE\", \"AAPL\", \"苹果\", \"TIM COOK\", \"库克\", \"IPHONE\"]}\n"
                "严格输出 JSON 格式，必须包含 'keywords' 键，值为字符串数组。"
            )
            user_prompt = f"请生成该股票的新闻过滤关键字: {clean_sym}"
            
            try:
                # 请求大模型
                result = await llm_client.generate(session, sys_prompt, user_prompt, None)
                
                if result and isinstance(result, dict) and "keywords" in result:
                    new_kws = result["keywords"]
                    if clean_sym not in new_kws:
                        new_kws.insert(0, clean_sym)
                        
                    # 🌟 核心修改 2：物理封杀一切容易引发误伤的短词和行业通用词
                    cleaned_kws = []
                    banned_words = {"ai", "us", "inc", "ltd", "corp", "the", "a", "an", "and", "of", "stock", "gpu", "cpu", "ev", "car", "chip"}
                    for r in new_kws:
                        k = str(r).lower().strip()
                        if len(k) > 1 and k not in banned_words:
                            cleaned_kws.append(k)
                            
                    cleaned_kws = list(set(cleaned_kws))
                    
                    # 存入内存并物理落盘
                    kb[clean_sym] = cleaned_kws
                    cls._save_kb()
                    logger.info(f"✅ [实体认知] {clean_sym} 关键字学习完成并已缓存: {cleaned_kws}")
                    return cleaned_kws
            except Exception as e:
                logger.error(f"💥 AI 生成实体关键字失败: {e}")
            
            # 兜底：如果大模型罢工，就拿股票代码本身当关键字，先存起来防止无限重试
            fallback_kws = [clean_sym.lower()]
            kb[clean_sym] = fallback_kws
            cls._save_kb()
            return fallback_kws

    @classmethod
    async def filter_news_stream(cls, 
                                 symbol: str, 
                                 raw_news: List[Dict[str, Any]], 
                                 title_key: str, 
                                 summary_key: str,
                                 llm_client: Any,
                                 session: aiohttp.ClientSession) -> List[Dict[str, Any]]:
        """
        🛡️ 核心规则 3：提供给 Finnhub/AKShare 调用的异步一站式过滤接口。
        内部自动处理大模型请求与物理过滤。
        """
        if not raw_news:
            return []
            
        # 1. 确保拿到字典（带缓存自动寻址机制）
        keywords = await cls._ensure_keywords(symbol, llm_client, session)
        
        # 🌟 核心修复 2：最终安全网，防止非法词汇渗透
        safe_kws = [k for k in keywords if len(k) > 1]
        if not safe_kws:
            safe_kws = [cls._normalize_symbol(symbol).lower()]
        
        # 2. 本地极速物理匹配
        filtered_news = []
        for news in raw_news:
            title = str(news.get(title_key, '')).lower()
            summary = str(news.get(summary_key, '')).lower()
            full_text = f"{title} {summary}"
            
            is_hit = False
            for kw in safe_kws:
                # 🌟 核心修改 3：引入正则单词边界（Word Boundary）防误杀
                # 如果关键字全是英文字母，必须作为一个独立的单词出现。
                # 避免 "mac" 匹配到 "machine"，"arm" 匹配到 "farm" 等现象。
                if kw.isascii() and kw.isalpha():
                    pattern = r'\b' + re.escape(kw) + r'\b'
                    if re.search(pattern, full_text):
                        is_hit = True
                        break
                else:
                    # 中文或混合词，由于没有严格空格分词，直接子串匹配依然最稳妥
                    if kw in full_text:
                        is_hit = True
                        break
                        
            if is_hit:
                filtered_news.append(news)
                
        discarded = len(raw_news) - len(filtered_news)
        if discarded > 0:
            logger.debug(f"🧹 [物理提纯] {symbol} 共拦截 {discarded} 篇缺少核心关键字的噪音新闻。")
            
        return filtered_news