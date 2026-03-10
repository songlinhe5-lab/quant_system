import logging
import pandas as pd
from typing import List, Optional
from src.core.models import StockEntity

logger = logging.getLogger("HKMarketParser")

class HKMarketParser:
    """港股行情数据清洗器：纯函数，无状态"""

    @staticmethod
    def parse_futu_tick(symbol: str, price: float, volume: int, current_time: float) -> StockEntity:
        """解析富途底层 C++ 回调传来的碎数据"""
        # 富途的 symbol 已经是 "HK.00700" 格式
        return StockEntity(
            symbol=symbol,
            price=float(price),
            volume=int(volume),
            timestamp=current_time,
            engine="Futu_LV2"
        )

    @staticmethod
    def parse_akshare_rest(ak_data: pd.DataFrame, symbols: List[str], current_time: float) -> List[StockEntity]:
        """解析 AKShare 全市场快照 DataFrame"""
        entities = []
        if ak_data is None or ak_data.empty:
            return entities

        for symbol in symbols:
            try:
                # 符号转换：HK.00700 -> 00700
                ak_symbol = symbol.replace("HK.", "")
                stock_row = ak_data[ak_data['代码'] == ak_symbol]
                
                if not stock_row.empty:
                    price = float(stock_row['最新价'].iloc[0])
                    vol = int(stock_row['成交量'].iloc[0]) if '成交量' in stock_row else 0
                    
                    if price > 0:
                        entities.append(StockEntity(
                            symbol=symbol,
                            price=price,
                            volume=vol,
                            timestamp=current_time,
                            engine="AKShare_Fallback"
                        ))
            except Exception as e:
                logger.debug(f"解析 AKShare 数据异常: {e} | 标的: {symbol}")
        return entities

    @staticmethod
    def parse_yfinance_rest(symbol: str, df_data: pd.DataFrame, current_time: float) -> Optional[StockEntity]:
        """解析 YFinance 历史 K 线字典"""
        if df_data is None or df_data.empty:
            return None
            
        try:
            price = float(df_data['Close'].iloc[-1])
            vol = int(df_data['Volume'].iloc[-1])
            
            if price > 0:
                return StockEntity(
                    symbol=symbol,
                    price=price,
                    volume=vol,
                    timestamp=current_time,
                    engine="YFinance_Fallback"
                )
        except Exception as e:
            logger.debug(f"解析 YFinance 数据异常: {e} | 标的: {symbol}")
        return None