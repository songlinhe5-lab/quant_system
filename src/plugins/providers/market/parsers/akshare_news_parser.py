
import hashlib
from dateutil import parser as dt_parser

import pandas as pd
from typing import List
from src.plugins.domain_events import NewsEvent

class AKShareNewsParser:
    """清洗东方财富的新闻数据"""
    @staticmethod
    def parse_em_stock_news(plugin_id: str, symbol: str, df: pd.DataFrame, current_ts: float) -> List[NewsEvent]:
        events = []
        if df is None or df.empty: return events
        
        # 逆序保证时序从老到新
        for _, row in df.iloc[::-1].iterrows():
            title = str(row.get('新闻标题', '')).strip()
            content = str(row.get('新闻内容', '')).strip()
            raw_time_str = str(row.get('发布时间', '')).strip()
            
            # 容错处理：部分快讯可能只有标题没有内容
            if not content and title:
                content = title
                
            if not title: continue
            
            # 采用标题+内容生成复合哈希，确保精确排重
            content_hash = hashlib.md5((title + content).encode('utf-8')).hexdigest()
            
            published_ts = current_ts
            if raw_time_str and raw_time_str.lower() != "nan":
                try:
                    published_ts = dt_parser.parse(raw_time_str).timestamp()
                except Exception: pass

            event = NewsEvent(
                timestamp=current_ts,
                source_plugin=plugin_id,
                symbol=symbol,
                title=title,
                content=content[:800], 
                source="EastMoney(AKShare)",
                published_ts=published_ts,
                translated_title=title,          # 🌟 东方财富直接在此填入中文
                translated_content=content[:800] # 🌟 东方财富直接在此填入中文 
            )
            
            # 挂载哈希供查重
            setattr(event, "_content_hash", content_hash)
            events.append(event)
            
        return events