import logging
from typing import Callable, Optional

from src.plugins.clients.futu.futu_lv2_client import FutuLV2Client

logger = logging.getLogger("FutuClient")

class FutuClient:
    """
    🌐 Futu 全局统一客户端 (Singleton Facade)
    采用门面模式，统一暴露底层各个子系统模块。
    未来增加交易(Trade)、期权(Options)等模块时，直接在此挂载即可。
    """
    _instance = None
    _initialized = False

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(FutuClient, cls).__new__(cls)
        return cls._instance

    def __init__(self, host: str = "127.0.0.1", port: int = 11111):
        # 单例防护
        if self._initialized:
            return
            
        self.host = host
        self.port = port
        
        # 🌟 组合底层专业引擎 (门面模式的核心)
        self.lv2 = FutuLV2Client(self.host, self.port)
        
        # 🚀 预留未来扩展位：
        # self.trade = FutuTradeClient(self.host, self.port) 
        
        self._initialized = True
        
    # ==========================================
    # 🌟 门面代理接口 (Facade Proxies) - 彻底向外层屏蔽 .lv2 子系统
    # ==========================================
    
    def set_callback(self, callback: Callable):
        """代理：注册 Tick 接收回调"""
        self.lv2.set_callback(callback)

    def connect(self) -> bool:
        """代理：建立物理连接"""
        return self.lv2.connect()

    def subscribe(self, symbols: list) -> bool:
        """代理：增量挂载新标的"""
        return self.lv2.subscribe(symbols)

    def unsubscribe(self, symbols: list) -> bool:
        """代理：卸载标的"""
        return self.lv2.unsubscribe(symbols)

    def get_market_snapshot(self, symbols: list) -> tuple:
        """代理：获取市场快照"""
        return self.lv2.get_market_snapshot(symbols)
        
    def request_history_kline(self, symbol: str, start: str, end: str, ktype, autype, max_count: int, page_req_key: Optional[bytes] = None):
        """代理：向富途请求历史 K 线"""
        return self.lv2.request_history_kline(symbol, start, end, ktype, autype, max_count, page_req_key)
    
    def get_order_book(self, symbol: str, num: int = 10) -> tuple:
        """代理：获取 LV2 订单簿盘口"""
        return self.lv2.get_order_book(symbol, num)
    
    def get_broker_queue(self, symbol: str) -> tuple:
        """代理：获取 LV2 经纪队列"""
        return self.lv2.get_broker_queue(symbol)

    def get_stock_filter(self, market, filter_list, plate_code=None, begin=0, num=200) -> tuple:
        """代理：条件选股"""
        return self.lv2.get_stock_filter(market, filter_list, plate_code, begin, num)

    @property
    def is_connected(self) -> bool:
        """代理：暴露连接状态"""
        return self.lv2.is_connected

    def close(self):
        """安全统一下线所有富途子系统连接"""
        self.lv2.close()
        logger.info("🔌 [FutuClient] 全局子系统网络资源已安全释放。")