import logging
import asyncio
import pandas as pd
from futu import OpenQuoteContext, SubType, StockQuoteHandlerBase, RET_OK

logger = logging.getLogger("FutuClient")

class FutuLV2QuoteHandler(StockQuoteHandlerBase):
    """底层拦截器：只负责将 C++ 回调安全转入 asyncio 主循环"""
    def __init__(self, callback, loop):
        super().__init__()  # 🌟 修复富途 SDK 退出报错的关键！
        self.callback = callback
        self.loop = loop

    def on_recv_rsp(self, rsp_pb):
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code == RET_OK:
            if isinstance(data, pd.DataFrame):
                for _, row in data.iterrows():
                    self._safe_dispatch(row['code'], row['last_price'], row['volume'])
            elif isinstance(data, list):
                for row in data:
                    self._safe_dispatch(row['code'], row['last_price'], row['volume'])
        return RET_OK, data

    def _safe_dispatch(self, symbol, price, volume):
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.callback, symbol, price, volume)

class FutuLV2Client:
    """富途行情客户端管理"""
    def __init__(self, host: str, port: int, on_tick_callback):
        self.host = host
        self.port = port
        self.on_tick_callback = on_tick_callback
        self.quote_ctx = None
        self.is_connected = False
        self.loop = asyncio.get_running_loop()

    def connect_and_subscribe(self, symbols: list) -> bool:
        """建立连接并订阅"""
        try:
            self.quote_ctx = OpenQuoteContext(host=self.host, port=self.port)
            self.quote_ctx.set_handler(FutuLV2QuoteHandler(self.on_tick_callback, self.loop))
            ret, data = self.quote_ctx.subscribe(symbols, [SubType.QUOTE], is_first_push=True)
            
            if ret == RET_OK:
                self.is_connected = True
                logger.info(f"🟢 富途 LV2 订阅成功: {symbols}")
                return True
            else:
                logger.error(f"❌ 富途订阅失败: {data}")
                self.close()
                return False
        except Exception as e:
            logger.error(f"💥 富途行情连接崩溃: {e}")
            self.close()
            return False

    def close(self):
        self.is_connected = False
        if self.quote_ctx:
            self.quote_ctx.close()
            self.quote_ctx = None