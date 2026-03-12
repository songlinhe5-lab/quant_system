
from asyncio.log import logger
import time
from dateutil import parser

import pandas as pd
from typing import List
from src.core.context import SystemContext
from src.plugins.domain_events import NewsEvent

class AKShareNewsParser:
    """纯函数：将 AKShare 的脏数据洗成高洁净度的 NewsEvent"""
    
    @staticmethod
    def parse_em_stock_news(context: 'SystemContext', symbol: str, raw_df: pd.DataFrame) -> List['NewsEvent']:
        if raw_df is None or raw_df.empty:
            return []
        
        events = []
        # 以系统当前时间作为极端情况下的兜底时间
        fallback_ts = context.now_ts
        
        # AKShare 东方财富接口通常包含：'新闻标题', '新闻内容', '发布时间', '新闻链接'
        for _, row in raw_df.iterrows():
            raw_time_str = str(row.get('发布时间', '')).strip()
            final_ts_float = fallback_ts
            
            # 🌟 核心时空转换逻辑：String -> Float
            if raw_time_str and raw_time_str.lower() != "nan":
                try:
                    # 使用 dateutil.parser 智能识别绝大部分时间字符串
                    dt_obj = parser.parse(raw_time_str)
                    
                    # 转换为绝对的 Unix Float 时间戳
                    # 注意：AKShare 获取的东方财富数据默认是北京时间。
                    # parser.parse 若未解析出时区，会生成 naive datetime。
                    # 在国内 VPS 上直接 dt_obj.timestamp() 通常能得到正确对应本地时区的值。
                    final_ts_float = dt_obj.timestamp()
                except Exception as e:
                    # 容错降级：如果遇到奇葩字符串，静默回退到系统当前时间
                    logger.error(f"新闻时间解析失败 [{raw_time_str}]: {e}，降级使用兜底时间。")
                    pass
            
            events.append(NewsEvent(
                source_plugin="AKShareNewsParser",
                # ⏳ 系统总线时间：当前系统处理此时的时间
                timestamp=context.now_ts,  
                
                # ⏳ 真实物理时间：新闻发生的那一刻
                published_ts=final_ts_float, 
                
                symbol=symbol,
                title=str(row.get('新闻标题', '')),
                content=str(row.get('新闻内容', '')),
                source="EastMoney_AKShare",
                impact_level="NORMAL"
            ))
            
        return events