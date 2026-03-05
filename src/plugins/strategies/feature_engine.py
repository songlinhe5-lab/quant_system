# src/plugins/strategies/feature_engine.py
import logging
from collections import deque
from typing import Dict, Any
from src.core.models import StockEntity
from src.plugins.strategies.factor_lib import FactorLib

logger = logging.getLogger("feature_engine")

class FeatureEngine:
    def __init__(self, max_window: int = 20):
        self.max_window = max_window
        self._price_history: Dict[str, deque] = {}
        self._volume_history: Dict[str, deque] = {}

    def push_and_extract(self, entity: StockEntity) -> Dict[str, Any]:
        symbol = entity.symbol
        
        # 1. 初始化队列
        if symbol not in self._price_history:
            self._price_history[symbol] = deque(maxlen=self.max_window)
            self._volume_history[symbol] = deque(maxlen=self.max_window)
            
        # 2. 压入新数据
        self._price_history[symbol].append(entity.price)
        self._volume_history[symbol].append(entity.volume)
        
        # 3. 提取列表用于计算
        prices = list(self._price_history[symbol])
        volumes = list(self._volume_history[symbol])
        
        # 4. 计算纯数值因子
        sma_3 = FactorLib.calc_sma(prices, 3)
        sma_5 = FactorLib.calc_sma(prices, 5)
        mom_pct = FactorLib.calc_momentum(prices, 3) * 100
        volatility = FactorLib.calc_volatility(prices, 5)
        vol_ratio = FactorLib.calc_volume_ratio(volumes, 5)
        
        # 5. 组装 LLM 友好的特征包 (把数值转成带符号的直观字符串)
        features = {
            "symbol": symbol,
            "current_price": entity.price,
            "data_points_collected": len(prices),
            "indicators": {
                "SMA_3": round(sma_3, 2),
                "SMA_5": round(sma_5, 2),
                # 强制带上正负号，如 "+3.86%" 或 "-1.20%"
                "momentum_3_period": f"{mom_pct:+.2f}%", 
                # 告诉 AI 这个波动率是大还是小
                "volatility": f"{volatility:.4f} (High)" if volatility > 0.01 else f"{volatility:.4f} (Normal)",
                # 告诉 AI 成交量放大了几倍
                "volume_surge_ratio": f"{vol_ratio:.2f}x" 
            },
            "recent_prices": prices[-3:]
        }
        
        return features