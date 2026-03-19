import logging
from typing import Optional
from src.plugins.clients.finnhub.finnhub_rest_client import FinnhubRestClient
from src.plugins.clients.finnhub.finnhub_ws_client import FinnhubWSClient

logger = logging.getLogger("FinnhubClient")

class FinnhubClient:
    """
    🌐 Finnhub 全局统一客户端 (Singleton Facade)
    采用门面模式，统一暴露出 REST 短链接池与 WS 长链接守护引擎。
    """
    _instance = None
    _initialized = False

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(FinnhubClient, cls).__new__(cls)
        return cls._instance

    def __init__(self, api_key: str = ""):
        if self._initialized:
            # 单例：后续无参实例化直接返回已有对象
            return
            
        self.api_key = api_key
        
        # 组合双引擎
        self.rest = FinnhubRestClient(api_key)
        self.ws = FinnhubWSClient(api_key)
        
        self._initialized = True

    async def initialize(self):
        """初始化异步资源（如 TCP 连接池），需在 Event Loop 内调用"""
        await self.rest.initialize()
        logger.info("✅ [FinnhubClient] 全局单例引擎初始化完成。")

    async def close(self):
        """安全释放所有网络资源"""
        await self.ws.close()
        await self.rest.close()
        logger.info("🔌 [FinnhubClient] 全局网络资源已安全释放。")