from datetime import datetime
import logging
import asyncio
import time
from zoneinfo import ZoneInfo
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
            # 🌟 遥测基准点：捕获底层 C++ 刚接到网络包的物理时间
            recv_time = time.time() 
            
            if isinstance(data, pd.DataFrame):
                # 🚨 性能修复：严禁在超高频环境使用 iterrows()
                # 改用 to_dict 批量转原生字典，性能提升百倍，彻底消灭队列积压！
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
                # 🚨 性能修复：放弃极慢的 pd.to_datetime，改用原生 strptime
                # dt_str = f"{date_str} {time_str}"
                # dt_naive = pd.to_datetime(dt_str)
                dt_naive = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M:%S")
                
                # 🌍 智能时区判定：美股用美东时间，港股/A股用北京时间
                if symbol.startswith('US.'):
                    tz = ZoneInfo('US/Eastern')
                else:
                    tz = ZoneInfo('Asia/Shanghai')
                    
                # 赋予时区属性并提取绝对秒数
                dt_aware = dt_naive.replace(tzinfo=tz)
                real_timestamp = dt_aware.timestamp()
        except Exception as e:
            # 提取失败保持静默，Provider 的 _on_futu_tick_received 会用 now_ts 兜底
            pass 

        if not self.loop.is_closed():
            # 🌟 投递 4 个参数，完美契合 Provider 的新签名
            # 增加 recv_time 传递，用于精准测量本地管道延迟
            self.loop.call_soon_threadsafe(self.callback, symbol, price, volume, real_timestamp, recv_time)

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
            # 🌟 核心改进：解决 "code_list is null" 报错
            # 如果没有标的，只需确认物理连接开启，不发送 subscribe 指令
            if not symbols:
                logger.info("📡 富途物理链路已建立 (等待网关下发初始标的...)")
                self.is_connected = True
                return True
            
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

    # 🌟 新增：供 MarketDataGateway 动态调拨兵力使用
    def subscribe(self, symbols: list) -> bool:
        """增量挂载新标的 (热拔插)"""
        if not self.is_connected or not self.quote_ctx:
            return False
        try:
            ret, data = self.quote_ctx.subscribe(symbols, [SubType.QUOTE], is_first_push=True)
            if ret == RET_OK:
                logger.info(f"🟢 富途 LV2 增量订阅成功: {symbols}")
                return True
            else:
                logger.error(f"❌ 富途增量订阅失败: {data}")
                return False
        except Exception as e:
            logger.error(f"💥 富途增量订阅异常: {e}")
            return False

    # 🌟 新增：供 MarketDataGateway 释放无用兵力使用
    def unsubscribe(self, symbols: list) -> bool:
        """卸载无用标的 (释放底层资源)"""
        if not self.is_connected or not self.quote_ctx:
            return False
        try:
            ret, data = self.quote_ctx.unsubscribe(symbols, [SubType.QUOTE])
            if ret == RET_OK:
                logger.info(f"🔴 富途 LV2 局部退订成功: {symbols}")
                return True
            else:
                logger.error(f"❌ 富途局部退订失败: {data}")
                return False
        except Exception as e:
            logger.error(f"💥 富途局部退订异常: {e}")
            return False
        
    def close(self):
        self.is_connected = False
        if self.quote_ctx:
            self.quote_ctx.close()
            self.quote_ctx = None
            
    def get_market_snapshot(self, symbols: list) -> tuple:
        """获取市场快照 (供上层查询合约规则等)"""
        if not self.is_connected or not self.quote_ctx:
            return -1, "Quote context not ready"
        try:
            return self.quote_ctx.get_market_snapshot(symbols)
        except Exception as e:
            logger.error(f"💥 富途获取快照异常: {e}")
            return -1, str(e)