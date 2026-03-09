import asyncio
from datetime import datetime
import json
import logging
import os
import time
import pandas as pd
from typing import List

# 富途官方底层 SDK
from futu import OpenQuoteContext, StockQuoteHandlerBase, RET_OK, SubType

from src.core.component import BaseComponent
from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import (
    TickEvent, 
    ProviderStatusEvent, 
    ConnectionStatus,
    StockEntity
)

logger = logging.getLogger("FutuStreamProvider")

# ==========================================
# 🧠 第二层：无状态防腐层 (The Parser)
# ==========================================
class FutuTickParser:
    """纯函数解析器：负责将富途的底层 DataFrame 映射为系统的强类型 TickEvent"""
    
    @staticmethod
    def parse_quote(raw_df: pd.DataFrame) -> List[TickEvent]:
        if raw_df is None or raw_df.empty:
            return []
            
        events = []
        for _, row in raw_df.iterrows():
            time_str = f"{row.get('data_date', '')} {row.get('data_time', '')}"
            try:
                # 假设富途返回的是本地时间
                dt_obj = datetime.strptime(time_str, "%Y-%m-%d %H:%M:%S")
                ts_float = dt_obj.timestamp()
            except Exception:
                # 兜底方案：如果解析失败，使用系统当前时间
                ts_float = time.time()
            # 1. 组装实体
            entity = StockEntity(
                symbol=str(row.get('code', '')),
                price=float(row.get('last_price', 0.0)),
                volume=int(row.get('volume', 0)),
                timestamp=ts_float,
                engine="FutuOpenD"
            )
            
            # 2. 封装进标准事件信封
            events.append(TickEvent(
                event_id=f"futu_tick_{entity.symbol}_{entity.timestamp}",
                source_plugin="FutuStreamProvider",
                entity=entity,
            ))
        return events

# ==========================================
# 🔌 桥接层：富途异步回调监听器 (The Bridge)
# ==========================================
class AsyncQuoteHandler(StockQuoteHandlerBase):
    """
    底层的底：继承自富途 SDK。
    由于富途的回调是在它自己的独立线程中触发的，这个类负责将数据搬运到我们的 EventBus。
    """
    # 🌟 架构师魔法：在这里向 IDE 声明，我会有这两个属性！
    # 注意：这里没有等号，只是声明类型 (Type Hinting)
    event_bus: 'EventBus'
    loop: asyncio.AbstractEventLoop
    context: 'SystemContext'
    
    # ⚠️ 坚决不写 __init__
    
    def on_recv_rsp(self, rsp_pb):
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code == RET_OK and isinstance(data, pd.DataFrame):
            # 1. 扔给防腐层洗干净
            tick_events = FutuTickParser.parse_quote(data)
            
            # 2. 疯狂向总线倾泻弹药
            for event in tick_events:
                # 🌟 [核心插入点] 在这里顺手记录全局最新价
                if not hasattr(self.context, 'current_prices'):
                    self.context.current_prices = {}
                self.context.current_prices[event.entity.symbol] = event.entity.price
                # 💡 如果你的 EventBus 支持线程安全发布，最好用 publish_threadsafe
                # self.event_bus.publish(event)
                # 🌟 跨线程投递魔法！
                # 无论你在哪个线程，这行代码都会把 publish 动作强行推回主线程的队列中执行
                # 这样 EventBus 就能在正确的 async 环境下顺畅运转！
                self.loop.call_soon_threadsafe(self.event_bus.publish, event)
        else:
            logger.warning(f"⚠️ [富途底层警报] 收到异常行情包 | Code: {ret_code}")
                    
        return RET_OK, data

# ==========================================
# ⚙️ 第三层：符合 IStreamingProvider 契约的提供者
# ==========================================
class FutuStreamProvider(BaseComponent):
    """
    真正的调度包工头。它完美匹配 IStreamingProvider 协议 (Duck Typing)。
    不包含任何脏逻辑，只负责启停连接和分发网关的订阅指令。
    """
    def on_init(self) -> None:
        self.quote_ctx = None
        
        # 从上下文中动态读取富途网关配置，不写死
        futu_cfg = self.context.config.get("plugin_configs", {}).get("FutuStreamProvider", {})
        self.host = futu_cfg.get("host", "127.0.0.1")
        self.port = futu_cfg.get("port", 11111)

    async def startup(self):
        logger.info(f"📡 正在建立 FutuOpenD 行情长连接 [{self.host}:{self.port}]...")
        try:
            # 1. 建立底层 TCP 长连接
            self.quote_ctx = OpenQuoteContext(host=self.host, port=self.port)
            
            # 🌟 架构师魔法：在主线程运行 startup 时，徒手抓住当前的事件循环！
            current_loop = asyncio.get_running_loop()
            # ==========================================
            # 🌟 架构师魔法：属性注入 (Property Injection)
            # ==========================================
            # 1. 让富途用它原生的、无参的方式初始化 Handler，绝对安全！
            self.handler = AsyncQuoteHandler()
            
            # 2. 强行将信物塞给它，绕过 __init__ 陷阱
            self.handler.event_bus = self.event_bus
            self.handler.loop = current_loop
            self.handler.context = self.context
            self.quote_ctx.set_handler(self.handler)
            
            # 3. 向风控和网关宣告：我已就绪，没有盲飞！
            self.event_bus.publish(ProviderStatusEvent(
                provider_name="FutuStreamProvider",
                status=ConnectionStatus.CONNECTED,
                event_id="futu_stream_provider_startup"
            ))
            logger.info("🟢 FutuStreamProvider 已成功就绪，等待网关下达订阅指令。")
            
        except Exception as e:
            logger.error(f"❌ 富途底层连接建立失败: {e}")
            self.event_bus.publish(ProviderStatusEvent(
                provider_name="FutuStreamProvider",
                status=ConnectionStatus.ERROR,
                message=str(e),
                event_id="futu_stream_provider_startup_failed"
            ))

    async def shutdown(self):
        logger.info("📡 正在切断富途行情长连接...")
        if self.quote_ctx:
            self.quote_ctx.close()
            
        self.event_bus.publish(ProviderStatusEvent(
            provider_name="FutuStreamProvider",
            status=ConnectionStatus.DISCONNECTED,
            event_id="futu_stream_provider_shutdown"
        ))

    # 🌟 核心契约实现 1：响应网关的订阅请求
    async def subscribe(self, symbols: List[str]) -> bool:
        if not self.quote_ctx:
            logger.error("❌ 无法订阅：富途底层连接尚未建立。")
            return False
            
        # 向富途发起真实订阅 (SubType.QUOTE 代表基础报价和 Tick)
        ret, data = self.quote_ctx.subscribe(symbols, [SubType.QUOTE], is_first_push=True)
        if ret == RET_OK:
            logger.info(f"🌊 [流量阀门开启] 成功向交易所订阅实盘流: {symbols}")
            
            # 💡 触发懒加载：顺手查一下这些股票的合约属性并永久缓存
            await self._lazy_load_contract_info(symbols)
            return True
        else:
            logger.error(f"❌ 富途订阅失败: {data}")
            return False

    # 🌟 核心契约实现 2：响应网关的退订请求
    async def unsubscribe(self, symbols: List[str]) -> bool:
        if not self.quote_ctx:
            return False
            
        ret, data = self.quote_ctx.unsubscribe(symbols, [SubType.QUOTE])
        if ret == RET_OK:
            logger.info(f"🛑 成功退订实盘流: {symbols}")
            return True
        return False
    
    async def _lazy_load_contract_info(self, symbols: List[str]):
        """异步懒加载合约信息，带磁盘持久化缓存与过期机制 (TTL)"""
        
        # 1. 初始化内存全局缓存池
        if not hasattr(self.context, 'lot_sizes'):
            self.context.lot_sizes = {}
            
        cache_file = "data/contract_lot_sizes.json"
        cache_ttl = 86400 * 7  # 缓存有效期：7 天 (静态数据没必要天天查)
        
        # 2. 尝试从本地磁盘加载缓存
        if os.path.exists(cache_file):
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    disk_cache = json.load(f)
                    
                # 检查缓存是否过期
                last_update = disk_cache.get("_last_update", 0)
                if time.time() - last_update < cache_ttl:
                    # 将磁盘缓存合并到内存
                    for sym, lot in disk_cache.get("data", {}).items():
                        if sym not in self.context.lot_sizes:
                            self.context.lot_sizes[sym] = lot
            except Exception as e:
                logger.warning(f"⚠️ 读取本地合约缓存失败: {e}，将重新获取。")

        # 3. 找出内存中依然缺失的股票（说明是新加的，或者磁盘缓存过期了）
        symbols_to_fetch = [sym for sym in symbols if sym not in self.context.lot_sizes]
        
        if not symbols_to_fetch:
            logger.debug(f"📦 [合约快照] {symbols} 的规则已全在缓存中，直接复用。")
            return

        logger.info(f"🔍 [网络拉取] 正在向富途柜台查询未知的合约规则: {symbols_to_fetch}")

        # 安全检查
        if not self.quote_ctx or not hasattr(self.quote_ctx, 'get_market_snapshot'):
            logger.warning("⚠️ quote_ctx 未就绪，无法查询。")
            return

        try:
            # 4. 通过网络查富途 API
            ret, data = await asyncio.to_thread(self.quote_ctx.get_market_snapshot, symbols_to_fetch)
            
            if ret == RET_OK and isinstance(data, pd.DataFrame):
                new_data_fetched = False
                for _, row in data.iterrows():
                    sym = row['code']
                    lot_size = int(row['lot_size'])
                    self.context.lot_sizes[sym] = lot_size
                    new_data_fetched = True
                
                logger.info(f"✅ [网络拉取完毕] 当前全局合约规则内存: {self.context.lot_sizes}")
                
                # 5. 🌟 异步更新到本地磁盘，供下次开机使用
                if new_data_fetched:
                    await asyncio.to_thread(self._save_contract_cache_to_disk, cache_file)
            else:
                logger.warning(f"⚠️ 合约信息查询失败，将使用默认值 100。错误: {data}")
                
        except Exception as e:
            logger.error(f"❌ 查询合约信息时发生异常: {e}", exc_info=True)

    def _save_contract_cache_to_disk(self, cache_file: str):
        """同步方法，放入线程池执行，防止写文件卡顿主线程"""
        try:
            os.makedirs(os.path.dirname(cache_file), exist_ok=True)
            cache_payload = {
                "_last_update": time.time(),
                "data": self.context.lot_sizes
            }
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(cache_payload, f, indent=4)
            logger.debug(f"💾 合约规则已持久化至磁盘: {cache_file}")
        except Exception as e:
            logger.error(f"❌ 写入合约缓存文件失败: {e}")