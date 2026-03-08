import asyncio
import logging
import pandas as pd
from typing import List, Dict, Any, cast

# 富途 SDK
from futu import OpenQuoteContext, RET_OK, KLType, AuType

from src.core.event_bus import EventBus
from src.core.context import SystemContext

logger = logging.getLogger("FutuHistory")

class FutuHistoricalProvider:
    """
    富途历史时空穿梭机。
    完美遵循 IHistoricalProvider 协议。专职负责在策略冷启动时，去交易所拉取历史 K 线。
    """
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        self.quote_ctx = None
        
        # 共享 FutuStreamProvider 的配置端口
        futu_cfg = self.context.config.get("plugin_configs", {}).get("FutuStreamProvider", {})
        self.host = futu_cfg.get("host", "127.0.0.1")
        self.port = futu_cfg.get("port", 11111)

    async def startup(self):
        """挂载连接，但不主动发消息（因为历史数据是按需拉取的）"""
        logger.info(f"📚 正在建立 FutuOpenD 历史数据通道 [{self.host}:{self.port}]...")
        try:
            # 建立一个专用于拉取历史的上下文（实盘流和历史流建议复用，但在简单架构中单独建也无妨）
            self.quote_ctx = OpenQuoteContext(host=self.host, port=self.port)
            logger.info("🟢 FutuHistoricalProvider 已就绪，随时响应网关回拨请求。")
        except Exception as e:
            logger.error(f"❌ 富途历史通道建立失败: {e}")

    async def shutdown(self):
        logger.info("📚 正在切断富途历史通道...")
        if self.quote_ctx:
            self.quote_ctx.close()

    # ==========================================
    # 🌟 核心契约实现：响应网关的历史拉取请求
    # ==========================================
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:
        """
        :param symbol: 如 'HK.00700'
        :param timeframe: 系统通用格式，如 '1M', '5M', '1D'
        :param limit: K线根数
        """
        if not self.quote_ctx:
            logger.error(f"❌ 无法拉取 {symbol} 历史，富途连接未就绪。")
            return []

        # 1. 将系统的 Timeframe 翻译成富途底层的枚举
        kl_type_map = {
            "1M": KLType.K_1M,
            "5M": KLType.K_5M,
            "15M": KLType.K_15M,
            "30M": KLType.K_30M,
            "60M": KLType.K_60M,
            "1D": KLType.K_DAY
        }
        futu_kl_type = kl_type_map.get(timeframe.upper(), KLType.K_5M) # 默认 5M

        logger.info(f"⏳ [历史穿梭] 正在向富途请求 {symbol} 的 {limit} 根 {timeframe} K线...")
        
        all_records = []
        page_req_key = None
        
        # 翻页循环保护伞
        while True:
            # 算出还需要多少根数据
            needed_count = limit - len(all_records)
            if needed_count <= 0:
                break
                
            # 每次最多只向富途要 1000 根，防止超载
            request_count = min(needed_count, 1000)

            # 发起底层调用
            ret, data, page_req_key = self.quote_ctx.request_history_kline(
                symbol, 
                start='', 
                end='', 
                ktype=futu_kl_type, 
                autype=AuType.QFQ,  # 坚定使用前复权
                max_count=request_count,
                page_req_key=page_req_key # 🌟 翻页书签
            )

            if ret == RET_OK and isinstance(data, pd.DataFrame) and not data.empty:
                # 统一时间戳字段
                if 'time_key' in data.columns:
                    data['timestamp'] = data['time_key']
                    
                records = data.to_dict('records')
                all_records.extend(records)
                
                logger.debug(f"📦 [历史深潜] 成功捞取一网: {len(records)} 根数据。")
                
                # 如果富途说没有下一页了，强制跳出
                if not page_req_key:
                    break
                    
                # 🌟 限频保命符：每次翻页强制休息 0.5 秒，防止触发 60次/30秒 熔断！
                await asyncio.sleep(0.5)
            else:
                logger.warning(f"⚠️ [历史深潜] {symbol} 捞取中断 | 状态码: {ret} | 信息: {data}")
                break

        # 最终组装与倒序截取 (确保给策略的是最精准的近期 limit 根)
        clean_records = cast(List[Dict[str, Any]], all_records[-limit:])
        logger.info(f"✅ [历史深潜] {symbol} 历史残卷打捞完毕，最终装填: {len(clean_records)} 根。")
        
        return clean_records
    
    async def fetch_fundamentals(self, symbol: str) -> Dict[str, Any]: 
        """获取公司基本面或财报快照"""
        return {}