import logging
import ccxt.pro as ccxtpro

logger = logging.getLogger("CCXTClient")

class CCXTClient:
    """
    🌐 CCXT 全局统一客户端 (Singleton Facade)
    专精于 7x24 小时加密资产网关，支持币安/OKX 等 100+ 交易所。
    负责维护底层的 WebSocket 异步连接池与速率限制防封。
    """
    _instance = None
    _initialized = False

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(CCXTClient, cls).__new__(cls)
        return cls._instance

    def __init__(self, exchange_id: str = "binance", api_key: str = "", secret: str = "", testnet: bool = True):
        if self._initialized:
            return
            
        self.exchange_id = exchange_id
        
        # 动态反射获取交易所类 (如 ccxt.pro.binance)
        exchange_class = getattr(ccxtpro, exchange_id)
        
        self.exchange = exchange_class({
            'apiKey': api_key,
            'secret': secret,
            'enableRateLimit': True,
            'options': {
                # 🌟 核心设定：默认挂载 U本位永续合约 (Perpetual Futures)
                'defaultType': 'future', 
            }
        })
        
        if testnet:
            # 强制开启测试网，保护真金白银
            self.exchange.set_sandbox_mode(True) 
            
        self.is_connected = True
        self._initialized = True
        logger.info(f"✅ [CCXTClient] {exchange_id.upper()} 异步衍生品引擎初始化完成 (测试网模式: {testnet})。")

    async def close(self):
        if self.exchange:
            await self.exchange.close()
            self.is_connected = False
            logger.info("🔌 [CCXTClient] 加密网关连接池已安全释放。")