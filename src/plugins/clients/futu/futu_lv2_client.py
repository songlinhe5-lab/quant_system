import logging
import asyncio
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
from typing import Optional, Callable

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
            # 🌟 遥测基准点：捕获底层 C++ 刚接到网络包的物理时间
            recv_time = time.time() 
            
            if isinstance(data, pd.DataFrame):
                # 🚨 性能修复：严禁在超高频环境使用 iterrows()
                records = data.to_dict('records')
                for row in records:
                    self._extract_and_dispatch(row, recv_time)
            elif isinstance(data, list):
                for row in data:
                    self._extract_and_dispatch(row, recv_time)
        return RET_OK, data

    def _extract_and_dispatch(self, row, recv_time):
        symbol = row.get('code', '')
        price = float(row.get('last_price', 0.0))
        volume = int(row.get('volume', 0))
        
        # 🌟 核心升级：提取真实时空坐标 (物理时间戳)
        real_timestamp = None
        try:
            date_str = str(row.get('data_date', ''))
            time_str = str(row.get('data_time', ''))
            
            if date_str and time_str and date_str != 'N/A' and time_str != 'N/A':
                dt_naive = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M:%S")
                
                # 🌍 智能时区判定：美股用美东时间，港股/A股用北京时间
                if symbol.startswith('US.'):
                    tz = ZoneInfo('US/Eastern')
                else:
                    tz = ZoneInfo('Asia/Shanghai')
                    
                # 赋予时区属性并提取绝对秒数
                dt_aware = dt_naive.replace(tzinfo=tz)
                real_timestamp = dt_aware.timestamp()
        except Exception:
            pass 

        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.callback, symbol, price, volume, real_timestamp, recv_time)


class FutuLV2Client:
    """
    📉 富途 LV2 行情专用引擎 (Sub-system)
    专注于维护 OpenQuoteContext，处理订阅与底层回调。
    未来如果富途 API 大改版，只需在此类中修改，绝不波及上层 Facade。
    """
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.quote_ctx: Optional[OpenQuoteContext] = None
        self.is_connected = False
        
        self._on_tick_callback: Optional[Callable] = None
        self._loop = None

    def set_callback(self, callback: Callable):
        """动态注册 Tick 接收回调"""
        self._on_tick_callback = callback
        self._loop = asyncio.get_running_loop()

    def connect(self) -> bool:
        """建立底层物理连接 (同步阻塞方法，外部需用 to_thread 包装)"""
        if self.is_connected and self.quote_ctx:
            return True
            
        try:
            self.quote_ctx = OpenQuoteContext(host=self.host, port=self.port)
            if self._on_tick_callback and self._loop:
                self.quote_ctx.set_handler(FutuLV2QuoteHandler(self._on_tick_callback, self._loop))
            
            self.is_connected = True
            logger.info(f"📡 富途 OpenD 行情链路已建立 (Host: {self.host}:{self.port})")
            return True
        except Exception as e:
            logger.error(f"💥 富途行情连接崩溃: {e}")
            self.close()
            return False

    def subscribe(self, symbols: list) -> bool:
        """增量挂载新标的"""
        if not self.is_connected or not self.quote_ctx or not symbols:
            return False
        try:
            ret, data = self.quote_ctx.subscribe(symbols, [SubType.QUOTE], is_first_push=True)
            if ret == RET_OK:
                logger.info(f"🟢 富途 LV2 订阅成功: {symbols}")
                return True
            else:
                logger.error(f"❌ 富途订阅失败: {data}")
                return False
        except Exception as e:
            logger.error(f"💥 富途订阅异常: {e}")
            return False

    def unsubscribe(self, symbols: list) -> bool:
        """卸载标的"""
        if not self.is_connected or not self.quote_ctx or not symbols:
            return False
        try:
            ret, data = self.quote_ctx.unsubscribe(symbols, [SubType.QUOTE])
            if ret == RET_OK:
                logger.info(f"🔴 富途 LV2 退订成功: {symbols}")
                return True
            else:
                logger.error(f"❌ 富途退订失败: {data}")
                return False
        except Exception as e:
            logger.error(f"💥 富途退订异常: {e}")
            return False

    def get_market_snapshot(self, symbols: list) -> tuple:
        """获取市场快照 (供查合约规则等)"""
        if not self.is_connected or not self.quote_ctx:
            return -1, "Quote context not ready"
        try:
            return self.quote_ctx.get_market_snapshot(symbols)
        except Exception as e:
            logger.error(f"💥 富途获取快照异常: {e}")
            return -1, str(e)
        
    def request_history_kline(self, symbol: str, start: str, end: str, ktype, autype, max_count: int, page_req_key: Optional[bytes] = None):
        """同步阻塞方法：向富途请求历史 K 线 (供 Provider 的 to_thread 调用)"""
        if not self.is_connected or not self.quote_ctx:
            return -1, "Quote context not ready", None
        try:
            return self.quote_ctx.request_history_kline(
                symbol, start=start, end=end, ktype=ktype, 
                autype=autype, max_count=max_count, page_req_key=page_req_key
            )
        except Exception as e:
            logger.error(f"💥 富途历史K线拉取异常: {e}")
            return -1, str(e), None
        
    def get_order_book(self, symbol: str, num: int = 10) -> tuple:
        """实际提取订单簿十档盘口"""
        if not self.is_connected or not self.quote_ctx:
            return -1, "Quote context not ready"
        try:
            return self.quote_ctx.get_order_book(symbol, num=num)
        except Exception as e:
            logger.error(f"💥 富途获取盘口异常: {e}")
            return -1, str(e)
        
    def get_broker_queue(self, symbol: str) -> tuple:
        """实际提取经纪队列"""
        if not self.is_connected or not self.quote_ctx:
            return -1, "Quote context not ready"
        try:
            return self.quote_ctx.get_broker_queue(symbol)
        except Exception as e:
            logger.error(f"💥 富途获取盘口异常: {e}")
            return -1, str(e)

    def get_stock_filter(self, market, filter_list, plate_code=None, begin=0, num=200) -> tuple:
        """条件选股 (基于富途 OpenD)"""
        if not self.is_connected or not self.quote_ctx:
            return -1, "Quote context not ready"
        try:
            return self.quote_ctx.get_stock_filter(market, filter_list, plate_code, begin, num)
        except Exception as e:
            logger.error(f"💥 富途选股异常: {e}")
            return -1, str(e)

    def close(self):
        """安全释放 OpenD 行情连接"""
        self.is_connected = False
        if self.quote_ctx:
            self.quote_ctx.close()
            self.quote_ctx = None
            logger.info("🔌 富途 OpenD 行情链路已释放。")