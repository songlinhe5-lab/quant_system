import logging
from typing import List, Optional

import pandas as pd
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
        if raw_data.get("type") == "trade":
            for trade in raw_data["data"]:
                entities.append(StockEntity(
                    symbol=f"US.{trade['s']}",
                    price=float(trade['p']),
                    volume=int(trade['v']),
                    timestamp=current_time,
                    engine="Finnhub_WS"
                ))
        return entities
    
    @staticmethod
    def parse_akshare_us(df: pd.DataFrame, symbols: List[str], current_time: float) -> List[StockEntity]:
        """
        🌟 核心补齐：解析 AkShare (东方财富) 美股快照
        字段映射：'代码' -> AAPL, '最新价' -> Price, '成交量' -> Volume
        """
        entities = []
        if df is None or df.empty:
            return entities

        for symbol in symbols:
            try:
                # 提取纯代码部分，例如 "US.AAPL" -> "AAPL"
                clean_sym = symbol.split('.')[-1]
                # 🛡️ 核心修复：东方财富代码带有前缀（如 105.AAPL），必须用 endswith 匹配！
                matched_rows = df[df['代码'].astype(str).str.endswith(clean_sym)]
                
                if not matched_rows.empty:
                    price = float(matched_rows['最新价'].iloc[0])
                    # 东方财富美股成交量单位通常是“股”
                    vol = int(matched_rows['成交量'].iloc[0]) if '成交量' in matched_rows else 0
                    
                    if price > 0:
                        entities.append(StockEntity(
                            symbol=symbol,
                            price=price,
                            volume=vol,
                            timestamp=current_time,
                            engine="AkShare_US"
                        ))
            except Exception as e:
                logger.debug(f"AkShare 解析异常 [{symbol}]: {e}")
        return entities

    @staticmethod
    def parse_yfinance_rest(symbol: str, fast_info: dict, current_time: float) -> Optional[StockEntity]:
        """
        解析 yfinance fast_info 字典
        """
        try:
            # standard_symbol = f"US.{symbol}" if not symbol.startswith("US.") else symbol
           
            # yfinance 的 fast_info 提供的是当前实时价格 
            last_price = fast_info.get('last_price') or fast_info.get('previous_close')
            last_volume = fast_info.get('last_volume', 0)
            
            price = float(last_price) if last_price is not None else 0.0
            volume = int(last_volume) if last_volume is not None else 0
            
            if price > 0:
                return StockEntity(
                    symbol=symbol,
                    price=price,
                    volume=volume,
                    timestamp=current_time,
                    engine="YFinance_REST_Fallback"
                )
        except Exception as e:
            logger.debug(f"解析 YFinance 数据异常: {e} | 标的: {symbol}")
        return None