import logging
import aiohttp

from src.core.component import BaseComponent
from src.plugins.domain_events import NewsEvent
from src.core.models import ProviderStatusEvent, ConnectionStatus

logger = logging.getLogger("FinnhubNews")

# ==========================================
# 🔌 Client 层：纯粹的网络与传输层 (防流控、断线重连)
# ==========================================
class FinnhubNewsClient:
    """专职新闻抓取：只负责 HTTP 交互与异常转译"""
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def fetch_company_news(self, session: aiohttp.ClientSession, symbol: str, start_date: str, end_date: str) -> list:
        finnhub_sym = symbol.split(".")[-1]
        url = f"https://finnhub.io/api/v1/company-news?symbol={finnhub_sym}&from={start_date}&to={end_date}&token={self.api_key}"
        
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as response:
            # logger.debug(f"Fetching news for {symbol} from {start_date} to {end_date} response status: {response.status} data: {await response.text()}")
            if response.status == 200:
                data = await response.json()
                # 确保即使 API 返回异常格式，也严格遵守 list 契约
                return data if isinstance(data, list) else []
            elif response.status == 429:
                raise ConnectionRefusedError("HTTP 429: Rate Limit Exceeded")
            else:
                response.raise_for_status()
                return []
