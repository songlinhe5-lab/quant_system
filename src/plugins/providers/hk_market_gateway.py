import asyncio
import logging
import time
from typing import List
import pandas as pd
import yfinance as yf
import akshare as ak

# 导入富途行情相关库
from futu import OpenQuoteContext, SubType, StockQuoteHandlerBase, RET_OK

from core.component import BaseComponent
from src.core.event_bus import EventBus
from src.core.models import TickEvent, StockEntity

logger = logging.getLogger("HKMarketGateway")

# ==========================================
# 🔌 富途底层回调拦截器
# ==========================================
class FutuLV2QuoteHandler(StockQuoteHandlerBase):
    """拦截富途底层的 C++ 毫秒级推送，并将其转换为系统的 TickEvent"""
    def __init__(self, gateway):
        self.gateway = gateway

    def on_recv_rsp(self, rsp_pb):
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code == RET_OK:
            # 🌟 核心修复：消除 IDE 警告，动态兼容 DataFrame 和 List
            if isinstance(data, pd.DataFrame):
                # 绝大多数情况：富途返回的是 DataFrame
                for _, row in data.iterrows():
                    self._dispatch_tick(row['code'], row['last_price'], row['volume'])
            elif isinstance(data, list):
                # 防御性编程：如果 SDK 版本差异导致返回字典列表
                for row in data:
                    self._dispatch_tick(row['code'], row['last_price'], row['volume'])
        return RET_OK, data
    
    def _dispatch_tick(self, symbol, price, volume):
        """抽离出独立的投递函数，保持主回调整洁"""
        # 🌟 跨线程安全投递
        if hasattr(self.gateway, 'loop') and not self.gateway.loop.is_closed():
            self.gateway.loop.call_soon_threadsafe(
                self.gateway._publish_tick, 
                symbol, 
                float(price), # 确保是浮点数
                int(volume),  # 确保是整数
                "Futu_LV2"
            )

# ==========================================
# 🌊 港股多级降维网关核心
# ==========================================
class HKMarketGatewayProvider(BaseComponent):
    def on_init(self) -> None:
        self.symbols: List[str] = self.plugin_config.get("symbols", ["HK.00700"]) # 默认腾讯
        self.futu_host = self.plugin_config.get("futu_host", "127.0.0.1")
        self.futu_port = self.plugin_config.get("futu_port", 11111)
        self.poll_interval = self.plugin_config.get("poll_interval", 3.0)
        
        self.running = False
        self.futu_active = False
        self.quote_ctx = None
        
    async def startup(self):
        self.running = True
        # 🌟 捕获并保存主线程的异步事件循环
        self.loop = asyncio.get_running_loop()
        logger.info(f"🚀 HK Market Gateway 启动 | 监控清单: {self.symbols}")
        
        # 启动双引擎
        asyncio.create_task(self._futu_streaming_engine())
        asyncio.create_task(self._polling_engine())

    async def shutdown(self):
        self.running = False
        if self.quote_ctx:
            self.quote_ctx.close()
            logger.info("🔌 富途港股行情通道已关闭。")

    # ==========================================
    # 🚀 引擎一：富途 LV2 流式主引擎 (带指数退避)
    # ==========================================
    async def _futu_streaming_engine(self):
        retry_count = 0
        base_delay = 5   # 基础冷却 5 秒
        max_delay = 120  # 最大冷却 2 分钟

        while self.running:
            try:
                # 尝试建立 OpenD 行情连接
                self.quote_ctx = OpenQuoteContext(host=self.futu_host, port=self.futu_port)
                
                # 设置回调并订阅
                self.quote_ctx.set_handler(FutuLV2QuoteHandler(self))
                ret, data = self.quote_ctx.subscribe(self.symbols, [SubType.QUOTE], is_first_push=True)
                
                if ret == RET_OK:
                    self.futu_active = True
                    retry_count = 0  # 🌟 成功则清零冷却器
                    logger.info("🟢 成功打通 富途 LV2 港股极速行情流！")
                    
                    # 只要不抛异常，就一直在这里挂起，维持连接心跳
                    while self.running and self.futu_active:
                        await asyncio.sleep(1)
                else:
                    logger.error(f"❌ 富途订阅失败: {data}")
                    self.futu_active = False

            except Exception as e:
                self.futu_active = False
                logger.error(f"💥 富途行情连接崩溃: {e}")
            
            finally:
                if self.quote_ctx:
                    self.quote_ctx.close()

            # 🌟 指数退避与冷却机制
            if self.running:
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.warning(f"⏳ 触发退避防封锁策略，{delay} 秒后尝试第 {retry_count + 1} 次重连富途 OpenD...")
                await asyncio.sleep(delay)
                retry_count += 1

    # ==========================================
    # 🛡️ 引擎二：双重 REST 兜底轮询 (AKShare -> yfinance)
    # ==========================================
    async def _polling_engine(self):
        last_state = self.futu_active
        
        while self.running:
            # 状态切换广播
            if last_state != self.futu_active:
                if not self.futu_active:
                    logger.warning("🔄 [架构降级] 富途 LV2 断开，系统平滑切换至 AKShare/YF 轮询兜底模式！")
                else:
                    logger.info("🌊 [架构升级] 富途 LV2 恢复，REST 轮询自动进入压制状态。")
            last_state = self.futu_active

            # 如果主引擎挂了，启动备用方案
            if not self.futu_active:
                await self._fetch_fallback_data()
            
            await asyncio.sleep(self.poll_interval)

    async def _fetch_fallback_data(self):
        """统一获取兜底数据，优先 AKShare，失败则 yfinance"""
        try:
            # 1. 尝试 AKShare (东方财富实时数据) - 一次性拉取全市场最快
            ak_data = await asyncio.to_thread(ak.stock_hk_spot_em)
            
            for symbol in self.symbols:
                ak_symbol = symbol.replace("HK.", "") # HK.00700 -> 00700
                
                # 在 AKShare 中匹配
                stock_row = ak_data[ak_data['代码'] == ak_symbol]
                if not stock_row.empty:
                    price = float(stock_row['最新价'].iloc[0])
                    vol = int(stock_row['成交量'].iloc[0]) if '成交量' in stock_row else 0
                    self._publish_tick(symbol, price, vol, "AKShare")
                else:
                    # 如果 AKShare 没找到，触发终极 yfinance
                    await self._fetch_yfinance(symbol)

        except Exception as e:
            logger.error(f"⚠️ AKShare 兜底失败 ({e})，全线降级至 yfinance...")
            # 2. 终极兜底 yfinance
            for symbol in self.symbols:
                await self._fetch_yfinance(symbol)

    async def _fetch_yfinance(self, symbol: str):
        """第三级降落伞：yfinance"""
        try:
            # 符号转换：HK.00700 -> 0700.HK
            yf_symbol = symbol.replace("HK.", "")[1:] + ".HK" 
            ticker = yf.Ticker(yf_symbol)
            data = await asyncio.to_thread(lambda: ticker.history(period="1d"))
            
            if not data.empty:
                price = float(data['Close'].iloc[-1])
                vol = int(data['Volume'].iloc[-1])
                self._publish_tick(symbol, price, vol, "yfinance")
        except Exception as e:
            logger.debug(f"❌ yfinance 获取 {symbol} 失败: {e}")

    # ==========================================
    # 📢 总线发布器
    # ==========================================
    def _publish_tick(self, symbol: str, price: float, volume: int, source: str):
        event = TickEvent(
            event_id=f"TICK_{symbol}_{int(time.time()*1000)}",
            source_plugin=source,
            entity=StockEntity(
                symbol=symbol,
                price=price,
                volume=volume,
                timestamp=self.context.clock.now,
                engine=source
            )
        )
        self.event_bus.publish(event)
        logger.debug(f"⚡ [行情流] {symbol:<8} | 现价: {price:>8.3f} | 引擎: {source:<10}")