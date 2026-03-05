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
        
        # 5. 纯净版 LLM 特征包 (迎合量化 AI 的强迫症)
        features = {
            "symbol": symbol,
            "current_price": round(entity.price, 2),
            "data_points_collected": len(prices),
            "indicators": {
                "SMA_3": round(sma_3, 2),
                "SMA_5": round(sma_5, 2),
                "momentum_3_period": round(mom_pct / 100, 4), # 传纯小数，如 0.0386
                "volatility": round(volatility, 4),           # 纯小数
                "volume_surge_ratio": round(vol_ratio, 2)     # 纯小数，如 2.46
            },
            "recent_prices": [round(p, 2) for p in prices[-3:]]
        }
        
        return features