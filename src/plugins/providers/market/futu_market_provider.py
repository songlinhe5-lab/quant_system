import json
import logging
import asyncio
import os
import time
from typing import Any, List, Optional

import pandas as pd
try:
    import psutil
except ImportError:
    psutil = None

from src.plugins.domain_events import SystemTelemetryEvent
from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus
from src.plugins.providers.market.parsers.hk_market_parser import HKMarketParser

# 🌟 核心升级：引入全局门面单例 FutuClient
from src.plugins.clients.futu.futu_client import FutuClient
from futu import RET_OK

logger = logging.getLogger("FutuProvider")

class FutuMarketProvider(BaseComponent):
    """
    Futu 港美股高速 LV2 行情源 (v3.2 门面单例适配版)
    专精领域: 港股 (HK) 主力推流，美股 (US) 备用推流
    修复特性：
    1. 全面拥抱 FutuClient 单例门面，调用全部路由至 .lv2 行情子系统。
    2. 引入 _engine_task 状态锁，彻底解决并发风暴。
    3. 剥离同步阻塞操作，利用 asyncio.to_thread 防止主事件循环卡死。
    4. 新增退进机制 (Quiet Retry)：在异常断线重连期间保持 ERROR 静默，防止打断 YFinance 的兜底。
    """
    plugin_id = "FutuMarketProvider" 

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("FutuMarketProvider", {})
        self.futu_host = config.get("futu_host", "127.0.0.1")
        self.futu_port = config.get("futu_port", 11111)
        self.subscribed_symbols = set()
        
        # 🌟 挂载全局单例
        self.futu_client = FutuClient(host=self.futu_host, port=self.futu_port)
        
        self.running = False
        self._engine_task = None 
        
        # 遥测状态增强：记录采样窗口内的最大延迟
        self._telemetry_task = None
        self._max_net_latency = 0.0  # 窗口内最大网络延迟 (ms)
        self._max_proc_latency = 0.0 # 窗口内最大处理延迟 (ms)
        
        # 滑点采样硬阈值 (10秒)
        self.LATENCY_FILTER_THRESHOLD_S = 10.0
        
        # 初始化内存全局缓存池
        if not hasattr(self.context, 'lot_sizes'):
            self.context.lot_sizes = {}

    async def startup(self):
        self.running = True
        logger.info("📡 Futu 统一行情引擎组件已加载。")
        
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, 
            source_plugin=self.plugin_id,
            provider_name=self.plugin_id, 
            status=ConnectionStatus.DISCONNECTED,
            message="Initializing Engine..."
        ))
        
        if not self._engine_task or self._engine_task.done():
            logger.info("⚙️ [Futu] 正在点火后台守护协程...")
            self._engine_task = asyncio.create_task(self._futu_streaming_engine())
            
        # 启动独立系统遥测引擎 (System Observability)
        if not self._telemetry_task or self._telemetry_task.done():
            self._telemetry_task = asyncio.create_task(self._telemetry_engine())

    async def shutdown(self):
        self.running = False
        if self._engine_task and not self._engine_task.done():
            self._engine_task.cancel()
        if self._telemetry_task and not self._telemetry_task.done():
            self._telemetry_task.cancel()
            
        logger.info("🔌 Futu 引擎已断开。")
        
    # ==========================================
    # 📡 系统遥测核心引擎 (System Observability)
    # ==========================================
    async def _telemetry_engine(self):
        """硬件与网络系统遥测循环，驱动前端 Dashboard 大屏数据"""
        logger.info("📊 [遥测] 系统级硬件与网络监控点火...")
        
        if not psutil:
            logger.warning("⚠️ 未检测到 psutil 模块，部分资源数据 (CPU/RAM) 可能无法采集。")
        else:
            psutil.cpu_percent() 

        while self.running:
            try:
                await asyncio.sleep(5) 
                
                cpu_usage = psutil.cpu_percent() if psutil else 0.0
                ram_usage = psutil.virtual_memory().percent if psutil else 0.0
                disk_use = psutil.disk_usage(os.path.abspath(os.sep)).percent if psutil else 0.0
                
                active_tasks_count = len(asyncio.all_tasks())
                
                q_size = 0
                bus_any: Any = self.event_bus
                try:
                    target_queue = getattr(bus_any, 'queue', getattr(bus_any, '_queue', None))
                    if target_queue and hasattr(target_queue, 'qsize'):
                        q_size = target_queue.qsize()
                except Exception:
                    q_size = 0
                    
                self.event_bus.publish(SystemTelemetryEvent(
                    timestamp=time.time(),
                    source_plugin=self.plugin_id,
                    cpu_percent=cpu_usage,
                    ram_percent=ram_usage,
                    net_latency_ms=self._max_net_latency * 1000,
                    proc_latency_ms=self._max_proc_latency * 1000,
                    queue_size=q_size,
                    active_tasks=active_tasks_count,
                    disk_usage=disk_use
                ))
                
                self._max_net_latency = 0.0
                self._max_proc_latency = 0.0
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"⚠️ 系统遥测引擎采样异常: {e}")
    
    # ==========================================
    # 📚 合约基础信息懒加载 (Lot Size 持久化)
    # ==========================================
    async def _lazy_load_contract_info(self, symbols: List[str]):
        if not symbols:
            return

        cache_file = "data/contract_lot_sizes.json"
        cache_ttl = 86400 * 7  
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        
        if os.path.exists(cache_file):
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    disk_cache = json.load(f)
                    
                last_update = disk_cache.get("_last_update", 0)
                if time.time() - last_update < cache_ttl:
                    for sym, lot in disk_cache.get("data", {}).items():
                        if sym not in self.context.lot_sizes:
                            self.context.lot_sizes[sym] = lot
            except Exception as e:
                logger.warning(f"⚠️ 读取本地合约缓存失败: {e}，将重新获取。")

        symbols_to_fetch = [sym for sym in symbols if sym not in self.context.lot_sizes]
        if not symbols_to_fetch:
            return

        # 🌟 路由适配：判断子系统 lv2 是否连通
        if not self.futu_client or not getattr(self.futu_client.lv2, 'is_connected', False):
            logger.warning("⚠️ futu_client.lv2 未就绪，无法查询合约规则。")
            return

        logger.info(f"🔍 [网络拉取] 正在向富途柜台查询未知的合约规则: {symbols_to_fetch}")

        try:
            # 🌟 路由适配：调用子系统 lv2
            ret, data = await asyncio.to_thread(self.futu_client.lv2.get_market_snapshot, symbols_to_fetch)
            
            if ret == RET_OK and isinstance(data, pd.DataFrame):
                new_data_fetched = False
                for _, row in data.iterrows():
                    sym = row['code']
                    lot_size = int(row['lot_size'])
                    self.context.lot_sizes[sym] = lot_size
                    new_data_fetched = True
                
                if new_data_fetched:
                    await asyncio.to_thread(self._save_contract_cache_to_disk, cache_file)
            else:
                logger.warning(f"⚠️ 合约信息查询失败。错误: {data}")
                
        except Exception as e:
            logger.error(f"❌ 查询合约信息时发生异常: {e}", exc_info=True)
            
    def _save_contract_cache_to_disk(self, cache_file: str):
        try:
            data_to_save = {
                "_last_update": time.time(),
                "data": getattr(self.context, 'lot_sizes', {})
            }
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(data_to_save, f, ensure_ascii=False, indent=4)
        except Exception as e:
            logger.error(f"❌ 写入本地合约缓存文件失败: {e}")

    # ==========================================
    # 🌊 动态挂载与卸载
    # ==========================================
    async def subscribe(self, symbols: List[str]):
        if not symbols: return
        self.subscribed_symbols.update(symbols)
        logger.info(f"📤 [Futu 挂载] 新增监控: {symbols} | 当前总数: {len(self.subscribed_symbols)}")

        # 🌟 路由适配：lv2
        if self.futu_client and getattr(self.futu_client.lv2, 'is_connected', False):
            await self._lazy_load_contract_info(symbols)
            await asyncio.to_thread(self.futu_client.lv2.subscribe, list(symbols))

    async def unsubscribe(self, symbols: List[str]):
        if not symbols: return
        self.subscribed_symbols.difference_update(symbols)
        logger.info(f"📥 [Futu 卸载] 移除监控: {symbols} | 剩余总数: {len(self.subscribed_symbols)}")
        
        # 🌟 路由适配：lv2
        if self.futu_client and getattr(self.futu_client.lv2, 'is_connected', False):
            await asyncio.to_thread(self.futu_client.lv2.unsubscribe, list(symbols))

    # ==========================================
    # ⚡ 核心推流与事件转发
    # ==========================================
    def _on_futu_tick_received(self, symbol: str, price: float, volume: int, real_timestamp: Optional[float] = None, recv_time: Optional[float] = None):
        target_timestamp = real_timestamp if real_timestamp is not None else self.context.now_ts
        now_ts = time.time()
        
        if recv_time:
            if real_timestamp:
                net_lat = max(0.0, (recv_time - real_timestamp))
                if net_lat < self.LATENCY_FILTER_THRESHOLD_S:
                    self._max_net_latency = max(self._max_net_latency, net_lat)
            
            proc_lat = max(0.0, (now_ts - recv_time))
            self._max_proc_latency = max(self._max_proc_latency, proc_lat)
            
        entity = HKMarketParser.parse_futu_tick(symbol, price, volume, target_timestamp)
        entity.engine = "FutuOpenD"
        self.event_bus.publish(TickEvent(
            timestamp=self.context.now_ts,
            source_plugin=self.plugin_id,
            entity=entity
        ))

    async def _futu_streaming_engine(self):
        retry_count = 0
        base_delay, max_delay = 5, 120
        is_in_error_state = False 

        while self.running:
            if not is_in_error_state:
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                    provider_name=self.plugin_id, status=ConnectionStatus.CONNECTING
                ))
            else:
                logger.debug("🔄 Futu 正在静默尝试重连，保持 ERROR 状态以让出主路由权...")
            
            try:
                # 🌟 核心路由适配：先为 lv2 注册回调
                self.futu_client.lv2.set_callback(self._on_futu_tick_received)
                
                # 🌟 调用单例 lv2 子系统的建立连接
                success = await asyncio.to_thread(self.futu_client.lv2.connect)
                
                if success:
                    # 连通后发起存量订单订阅
                    if self.subscribed_symbols:
                        await asyncio.to_thread(self.futu_client.lv2.subscribe, list(self.subscribed_symbols))
                        await self._lazy_load_contract_info(list(self.subscribed_symbols))
                        
                    retry_count = 0
                    is_in_error_state = False 
                    self.event_bus.publish(ProviderStatusEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                        provider_name=self.plugin_id, status=ConnectionStatus.CONNECTED
                    ))
                    logger.info("✅ Futu 物理连接已就绪，状态置为 [CONNECTED]。")
                    
                    # 🌟 监控 lv2 子系统状态
                    while self.running and getattr(self.futu_client.lv2, 'is_connected', False):
                        await asyncio.sleep(1)
                else:
                    logger.error("❌ Futu 物理连接尝试失败。")
                        
            except Exception as e:
                logger.error(f"💥 Futu 守护引擎崩溃: {e}")
                    
            if self.running:
                self.event_bus.publish(ProviderStatusEvent(
                    timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                    provider_name=self.plugin_id, status=ConnectionStatus.ERROR
                ))
                is_in_error_state = True
                
                delay = min(base_delay * (2 ** retry_count), max_delay)
                logger.warning(f"⏳ Futu 异常脱机，{delay} 秒后重试 (已触发退进机制，备用通道现已完全接管)...")
                
                # 🌟 安全关闭子系统
                if self.futu_client:
                    self.futu_client.lv2.close()
                    
                await asyncio.sleep(delay)
                retry_count += 1