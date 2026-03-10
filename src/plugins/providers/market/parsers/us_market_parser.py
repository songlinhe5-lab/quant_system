import logging
from typing import List, Optional
from src.core.models import StockEntity

logger = logging.getLogger("USMarketParser")

class USMarketParser:
    """美股行情数据清洗器：纯函数，无状态"""

    @staticmethod
    def parse_finnhub_ws(raw_data: dict, current_time: float) -> List[StockEntity]:
        """
        解析 Finnhub WebSocket Trade 报文
        格式: {"data": [{"p": 150.5, "s": "AAPL", "t": 1600000000000, "v": 100}], "type": "trade"}
        """
        entities = []
        if raw_data.get("type") == "trade" and "data" in raw_data:
            for item in raw_data["data"]:
                try:
                    raw_symbol = item.get("s", "")
                    # 补齐系统级前缀: AAPL -> US.AAPL
                    standard_symbol = f"US.{raw_symbol}" if not raw_symbol.startswith("US.") else raw_symbol
                    
                    price = float(item.get("p", 0.0))
                    volume = int(item.get("v", 0))
                    # trade timestamp (ms -> s)
                    ts = float(item.get("t", 0)) / 1000.0 if item.get("t") else current_time
                    
                    if price > 0:
                        entities.append(StockEntity(
                            symbol=standard_symbol,
                            price=price,
                            volume=volume,
                            timestamp=ts,
                            engine="Finnhub_WS"
                        ))
                except Exception as e:
                    logger.debug(f"解析 Finnhub Tick 异常: {e} | 数据: {item}")
        return entities

    @staticmethod
    def parse_yfinance_rest(symbol: str, fast_info: dict, current_time: float) -> Optional[StockEntity]:
        """
        解析 yfinance fast_info 字典
        """
        try:
            standard_symbol = f"US.{symbol}" if not symbol.startswith("US.") else symbol
            
            last_price = fast_info.get('last_price')
            last_volume = fast_info.get('last_volume', 0)
            
            price = float(last_price) if last_price is not None else 0.0
            volume = int(last_volume) if last_volume is not None else 0
            
            if price > 0:
                return StockEntity(
                    symbol=standard_symbol,
                    price=price,
                    volume=volume,
                    timestamp=current_time,
                    engine="YFinance_REST_Fallback"
                )
        except Exception as e:
            logger.debug(f"解析 YFinance 数据异常: {e} | 标的: {symbol}")
        return None