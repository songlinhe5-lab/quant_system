import logging
import asyncio
import aiohttp
import time
from typing import Dict, Any, List, Optional

logger = logging.getLogger("FinnhubRestClient")

class FinnhubRestClient:
    """
    Finnhub REST API 独立客户端
    专注于：连接池管理 (ClientSession)、全局限流防封 (Rate Limiting)、标准化错误拦截
    """
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://finnhub.io/api/v1"
        
        # 连接池与会话
        self._session: Optional[aiohttp.ClientSession] = None
        
        # 🌟 全局限流器 (Rate Limiter) 核心组件
        self._request_timestamps: List[float] = []
        self._rate_limit_lock = asyncio.Lock()
        self.MAX_CALLS_PER_MINUTE = 55  # 预留 5 次缓冲，防范官方严格限额 (60次/分)

    async def initialize(self):
        """初始化全局共享的高性能 TCP 连接池"""
        if self._session is None or self._session.closed:
            # 开启 Keep-Alive，复用底层 TCP 握手，极大降低延迟
            connector = aiohttp.TCPConnector(limit=100, keepalive_timeout=300)
            self._session = aiohttp.ClientSession(connector=connector)
            logger.info("🌐 [FinnhubRestClient] REST 共享连接池已建立。")

    async def close(self):
        """安全释放网络资源"""
        if self._session and not self._session.closed:
            await self._session.close()
            logger.info("🔌 [FinnhubRestClient] REST 连接池已安全释放。")

    async def _wait_for_rate_limit(self):
        """核心限流算法：确保过去 60 秒内请求不超过 55 次"""
        async with self._rate_limit_lock:
            now = time.time()
            # 清理 60 秒之前的过期时间戳
            self._request_timestamps = [ts for ts in self._request_timestamps if now - ts < 60.0]
            
            # 如果额度用尽，强制当前协程排队休眠
            if len(self._request_timestamps) >= self.MAX_CALLS_PER_MINUTE:
                oldest_ts = self._request_timestamps[0]
                sleep_time = 60.0 - (now - oldest_ts) + 0.1  # 额外加 100ms 缓冲
                if sleep_time > 0:
                    logger.warning(f"⏳ [API 限流防封] 触及 Finnhub 速率红线，排队防抖休眠 {sleep_time:.2f} 秒...")
                    await asyncio.sleep(sleep_time)
                
                # 休眠结束后再次清理过期的请求
                now = time.time()
                self._request_timestamps = [ts for ts in self._request_timestamps if now - ts < 60.0]

            # 记录本次请求的发起时间
            self._request_timestamps.append(time.time())

    async def request(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """
        统一的 REST 请求底座。所有业务查询必须通过此方法。
        """
        if not self.api_key or self.api_key == "demo":
            raise ValueError("Finnhub API Key 未配置或为无效的 demo 凭证！")

        if self._session is None:
            await self.initialize()

        if params is None:
            params = {}
        params['token'] = self.api_key
        url = f"{self.base_url}/{endpoint}"

        # 🌟 必须经过限流防线的安检
        await self._wait_for_rate_limit()

        try:
            if self._session is None:
                raise RuntimeError("HTTP session is not initialized.")
            async with self._session.get(url, params=params) as response:
                if response.status == 200:
                    return await response.json()
                elif response.status == 429:
                    logger.error("🚨 [严重异常] 遭遇 HTTP 429 封禁！限流防线可能被击穿。")
                    raise Exception("Rate limit exceeded (HTTP 429)")
                elif response.status == 401:
                    logger.error("❌ [鉴权失败] HTTP 401: API Key 无效或权限不足。")
                    raise Exception("Unauthorized (HTTP 401)")
                else:
                    text = await response.text()
                    raise Exception(f"HTTP {response.status}: {text}")
        except Exception as e:
            logger.debug(f"⚠️ REST 请求失败 [{endpoint}]: {e}")
            raise

    # ==========================================
    # 📦 业务语义化封装 (供外层 AI 工具直接调用)
    # ==========================================
    
    async def get_company_news(self, symbol: str, start_date: str, end_date: str) -> List[Dict]:
        """获取公司历史新闻 (用于 NewsProvider)"""
        return await self.request("company-news", {"symbol": symbol, "from": start_date, "to": end_date})

    async def get_economic_calendar(self, start_date: str, end_date: str) -> Dict:
        """获取宏观经济日历 (用于 EconomicCalendarTool)"""
        return await self.request("calendar/economic", {"from": start_date, "to": end_date})

    async def get_insider_sentiment(self, symbol: str, start_date: str, end_date: str) -> Dict:
        """获取高管交易情绪 (用于 InsiderTradingTool)"""
        return await self.request("stock/insider-sentiment", {"symbol": symbol, "from": start_date, "to": end_date})