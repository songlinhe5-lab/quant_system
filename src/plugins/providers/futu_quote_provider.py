import logging
import time
from typing import Any, Dict, List, cast
from futu import KLType, OpenQuoteContext, StockQuoteHandlerBase, SubType, RET_OK
import pandas as pd

from core.component import BaseComponent
from src.core.context import SystemContext
from src.core.event_bus import EventBus
from src.core.models import MarketHistoryEvent, TickEvent, StockEntity

logger = logging.getLogger("futu_quote")

# ==========================================
# 1. 桥接层：将底层 C++ 线程回调转入系统总线
# ==========================================
class AsyncQuoteHandler(StockQuoteHandlerBase):
    """
    底层行情监听器：
    注意！这个类的 on_recv_rsp 方法是在富途底层独立的 C++ 线程中被唤醒的。
    必须使用 publish_threadsafe 安全地将事件扔回主线程的事件循环！
    """
    def __init__(self, event_bus: EventBus, context: SystemContext):
        super().__init__()
        self.event_bus = event_bus
        self.context = context

    def on_recv_rsp(self, rsp_pb):
        ret_code, data = super(AsyncQuoteHandler, self).on_recv_rsp(rsp_pb)
        if ret_code == RET_OK and isinstance(data, pd.DataFrame):
            # 遍历这批推过来的所有股票切片
            for _, row in data.iterrows():
                symbol = row['code']
                price = row['last_price']
                volume = row.get('volume', 0)
                update_time = row['data_date'] + " " + row['data_time'] # 真实交易所时间

                # 组装我们系统的标准 Tick 事件
                tick_event = TickEvent(
                    event_id=f"TICK_{symbol}_{int(time.time()*1000)}",
                    source_plugin="FutuQuoteProvider",
                    entity=StockEntity(
                        symbol=symbol, 
                        price=float(price), 
                        volume=int(volume),
                        timestamp=self.context.clock.now
                    )
                )
                
                # 🌟 核心：跨线程投递！
                self.event_bus.publish_threadsafe(tick_event)
                
        return RET_OK, data


# ==========================================
# 2. 插件层：真实行情订阅引擎
# ==========================================
class FutuQuoteProvider(BaseComponent):
    # def __init__(self, event_bus: EventBus, context: SystemContext):
    #     self.event_bus = event_bus
    #     self.context = context
    #     self.config = context.config.get("plugin_configs", {}).get("FutuQuoteProvider", {})
        
    #     self.host = self.config.get("host", "127.0.0.1")
    #     self.port = self.config.get("port", 11111)
        
    #     # ⚠️ 这里配置你周一准备狙击的港股猎物！
    #     self.target_symbols = ["HK.00700", "HK.03690", "HK.09988"]
        
    #     self.quote_ctx = None 
    def on_init(self):
        self.config = self.plugin_config
        self.host = self.config.get("host", "127.0.0.1")
        self.port = self.config.get("port", 11111)
        
        # ⚠️ 这里配置你周一准备狙击的港股猎物！
        self.target_symbols = ["HK.00700", "HK.03690", "HK.09988"]
        
        self.quote_ctx = None

    async def startup(self):
        logger.info(f"📡 正在连接富途行情网关 [{self.host}:{self.port}]...")
        self.quote_ctx = OpenQuoteContext(host=self.host, port=self.port)
        
        # 1. 注册异步桥接回调器
        self.handler = AsyncQuoteHandler(self.event_bus, self.context)
        self.quote_ctx.set_handler(self.handler)
        
        # 🌟 2. 启动前先干脏活：拉取历史 K 线，向全系统广播记忆
        self._broadcast_history_memory()
        
        # 2. 向富途服务器发起订阅请求 (订阅基础报价 QUOTE)
        ret, err_message = self.quote_ctx.subscribe(
            code_list=self.target_symbols,
            subtype_list=[SubType.QUOTE],  # 订阅基础报价
            is_first_push=True,            # 订阅成功后立刻推一次当前快照
            subscribe_push=True            # 保持后续的持续推送
        )
        if ret == RET_OK:
            logger.info(f"🟢 [真实行情源] 订阅极其成功！目标池: {self.target_symbols}")
            logger.info(f"🌊 正在监听真实市场的狂风暴雨... 等待周一开盘。")
        else:
            logger.error(f"❌ [真实行情源] 订阅失败，致命异常: {err_message}")

    async def shutdown(self):
        if self.quote_ctx:
            # 安全释放底层资源
            self.quote_ctx.close()
        logger.info("📡 富途真实行情源连接已断开。")
        
    def _broadcast_history_memory(self):
        if self.quote_ctx is None:
            logger.warning("⚠️ 无法拉取历史数据，底层引擎未连接！")
            return
        """向系统总线广播历史数据切片"""
        logger.info("🔥 [底层引擎] 正在从交易所抽取历史残卷，准备向总线广播...")
        for symbol in self.target_symbols:
            ret, data, _ = self.quote_ctx.request_history_kline(
                symbol, 
                ktype=KLType.K_5M, 
                max_count=20
            )

            # 修复 data 不是 DataFrame 时访问 empty 属性报错
            if ret == RET_OK and isinstance(data, pd.DataFrame) and not data.empty:
                closes = data['close'].tolist()
                # 1. 先拿到 Pandas 返回的原始列表
                raw_records = data.to_dict('records')
                
                # 🌟 2. 架构师魔法：向 Pylance 发誓，这里的 Key 绝对是纯字符串！
                historical_records = cast(List[Dict[str, Any]], raw_records)
                # 组装纯净的事件，发射给所有需要它的组件（比如 AI 大脑）
                hist_event = MarketHistoryEvent(
                    event_id=f"HIST_{symbol}_{int(time.time()*1000)}",
                    source_plugin="FutuQuoteProvider",
                    symbol=symbol,
                    timeframe="5M",
                    data=historical_records
                )
                # 因为 startup 是在主线程同步执行的，这里直接 publish 即可
                self.event_bus.publish(hist_event)
            else:
                logger.warning(f"⚠️ [底层引擎] 抽取 {symbol} 历史残卷失败。")