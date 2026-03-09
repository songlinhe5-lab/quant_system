
import time
from dateutil import parser

import pandas as pd
from typing import List
from src.core.models import NewsEvent

class AKShareNewsParser:
    """纯函数：将 AKShare 的脏数据洗成高洁净度的 NewsEvent"""
    
    @staticmethod
    def parse_em_stock_news(symbol: str, raw_df: pd.DataFrame, fallback_time: str) -> List[NewsEvent]:
        if raw_df is None or raw_df.empty:
            return []
        
        # 1. 确保 fallback_time 本身也是个合法的 float (应对上游可能传错的情况)
        try:
            fallback_ts = float(fallback_time)
        except (ValueError, TypeError):
            fallback_ts = time.time() # 终极兜底：当前物理时间
            
        events = []
        # AKShare 东方财富接口通常包含：'新闻标题', '新闻内容', '发布时间', '新闻链接'
        for _, row in raw_df.iterrows():
            # 优先使用真实发布时间，如果没有，则用 Provider 传进来的系统时间兜底
            news_time = str(row.get('发布时间', '')).strip()
            final_time = news_time if news_time else fallback_time
            
            # 🌟 核心时空转换逻辑：String -> Float
            final_ts_float = fallback_ts
            if news_time and news_time.lower() != "nan":
                try:
                    # 使用 parser.parse 智能识别几乎所有人类可读的日期格式
                    dt_obj = parser.parse(news_time)
                    
                    # 转换为绝对的 Unix Float 时间戳
                    final_ts_float = dt_obj.timestamp()
                except Exception as e:
                    # 如果遇到极度奇葩的字符串导致解析失败，静默降级为兜底时间
                    # logger.debug(f"新闻时间解析失败 [{raw_time_str}]: {e}")
                    pass
            
            events.append(NewsEvent(
                symbol=symbol,
                title=str(row.get('新闻标题', '')),
                content=str(row.get('新闻内容', '')),  # 如果没有内容，可能只有链接
                source="EastMoney_AKShare",
                timestamp=final_ts_float,
                impact_level="NORMAL",  # 默认级别，后续可由 AI 情绪分析重新打标
                event_id=str(row.get('新闻链接', ''))  # 添加 event_id 参数，使用新闻链接作为唯一标识
            ))
        return events