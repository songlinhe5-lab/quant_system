
import pandas as pd
from typing import List
from src.core.models import NewsEvent

class AKShareNewsParser:
    """纯函数：将 AKShare 的脏数据洗成高洁净度的 NewsEvent"""
    
    @staticmethod
    def parse_em_stock_news(symbol: str, raw_df: pd.DataFrame, fallback_time: str) -> List[NewsEvent]:
        if raw_df is None or raw_df.empty:
            return []
            
        events = []
        # AKShare 东方财富接口通常包含：'新闻标题', '新闻内容', '发布时间', '新闻链接'
        for _, row in raw_df.iterrows():
            # 优先使用真实发布时间，如果没有，则用 Provider 传进来的系统时间兜底
            news_time = str(row.get('发布时间', ''))
            final_time = news_time if news_time else fallback_time
            
            events.append(NewsEvent(
                symbol=symbol,
                title=str(row.get('新闻标题', '')),
                content=str(row.get('新闻内容', '')),  # 如果没有内容，可能只有链接
                source="EastMoney_AKShare",
                timestamp=final_time,
                impact_level="NORMAL",  # 默认级别，后续可由 AI 情绪分析重新打标
                event_id=str(row.get('新闻链接', ''))  # 添加 event_id 参数，使用新闻链接作为唯一标识
            ))
        return events