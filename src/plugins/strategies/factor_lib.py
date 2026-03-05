# src/plugins/strategies/factor_lib.py
import numpy as np
from typing import List

class FactorLib:
    """因子公式库：纯数学计算，无状态"""

    @staticmethod
    def calc_sma(prices: List[float], period: int) -> float:
        """计算简单移动平均线 (SMA)"""
        if not prices: return 0.0
        if len(prices) < period:
            return sum(prices) / len(prices)
        return sum(prices[-period:]) / period

    @staticmethod
    def calc_momentum(prices: List[float], period: int = 3) -> float:
        """计算动量 (涨跌幅百分比小数)"""
        if len(prices) < 2: return 0.0
        lookback = min(period, len(prices) - 1)
        old_price = prices[-(lookback + 1)]
        current_price = prices[-1]
        
        if old_price == 0: return 0.0
        return (current_price - old_price) / old_price

    @staticmethod
    def calc_volatility(prices: List[float], period: int = 5) -> float:
        """计算瞬时波动率 (标准差 / 均值)"""
        if len(prices) < 2: return 0.0
        recent_prices = prices[-period:]
        mean_price = sum(recent_prices) / len(recent_prices)
        if mean_price == 0: return 0.0
        
        std_dev = float(np.std(recent_prices))
        return std_dev / mean_price

    @staticmethod
    def calc_volume_ratio(volumes: List[int], period: int = 5) -> float:
        """计算成交量激增比 (当前量 / 过去均量)"""
        if len(volumes) < 2: return 1.0
        current_vol = volumes[-1]
        # 计算过去 period-1 期的平均量（不含当前）
        past_vols = volumes[-(period):-1] 
        if not past_vols: return 1.0
        
        avg_past_vol = sum(past_vols) / len(past_vols)
        if avg_past_vol == 0: return 1.0
        return current_vol / avg_past_vol