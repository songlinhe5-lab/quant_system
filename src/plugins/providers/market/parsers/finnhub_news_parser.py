import logging
from typing import List

from src.plugins.domain_events import NewsEvent

logger = logging.getLogger("FinnhubNewsParser")

# ==========================================
# 🧠 Parser 层：纯净的数据清洗与转译 (纯函数)
# ==========================================
class FinnhubNewsParser:
    """专职解析：将第三方脏 JSON 洗成高洁净度的 NewsEvent"""
    @staticmethod
    def parse_news(plugin_id: str, symbol: str, raw_news_list: list, current_ts: float) -> List[NewsEvent]:
        events = []
        # 按时间从小到大排序，保证时序连贯性
        sorted_news = sorted(raw_news_list, key=lambda x: x.get('datetime', 0))
        
        for item in sorted_news:
            news_id = str(item.get('id'))
            headline = item.get('headline', '')
            summary = item.get('summary', '')
            source = item.get('source', 'Finnhub')
            published_ts = float(item.get('datetime', current_ts))
            
            if not headline or not news_id: 
                continue

            event = NewsEvent(
                timestamp=current_ts,
                source_plugin=plugin_id,
                symbol=symbol,
                title=headline,
                content=summary[:800], # 截断防爆 Token
                source=source,
                published_ts=published_ts
            )
            # 动态挂载原始 ID 供 Provider 排重使用
            setattr(event, "_raw_news_id", news_id) 
            events.append(event)
            
        return events
