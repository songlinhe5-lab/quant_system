import logging
import pandas as pd
from typing import Dict, List, Any, Optional
from src.core.models import StockEntity

logger = logging.getLogger("FeatureEngine")

class FeatureEngine:
    """
    流式特征计算引擎 (Streaming Feature Engine)
    负责将离散的 Tick 聚合成 5 分钟 K 线，并实时滚动计算所有技术特征。
    """
    def __init__(self, max_window: int = 100):
        # 内部保留的最大 K 线根数
        self.max_window = max_window
        # 历史 K 线存储（只存已经收口的完整 K 线）
        self.market_data: Dict[str, pd.DataFrame] = {}
        # 🚨 新增：当前未收口 K 线的内存缓存（使用原生 dict 实现极速更新）
        self.current_bars: Dict[str, Optional[Dict[str, Any]]] = {}

    def bulk_load(self, symbol: str, history_data: List[Dict[str, Any]]):
        """
        [记忆重载]：将网关拉取的历史数据转换为内部 DataFrame
        """
        if not history_data:
            return
            
        df = pd.DataFrame(history_data)
        
        # 🌟 强力归一化：将各种可能的列名映射到系统标准契约
        column_mapping = {
            'close': 'close_price', 'open': 'open_price', 
            'high': 'high_price', 'low': 'low_price',
            'Close': 'close_price', 'Open': 'open_price', 
            'High': 'high_price', 'Low': 'low_price'
        }
        df.rename(columns=column_mapping, inplace=True)
        
        # 🌟 核心修复：强制使用 unit='s' 和 utc=True
        # 1. 防止 1.7e9 级别的秒级时间戳被误判为 1970 年的纳秒。
        # 2. 确保索引是时区觉醒的 (Aware)，防止后续比较报错。
        df['datetime'] = pd.to_datetime(df['timestamp'], unit='s', utc=True)
        df.set_index('datetime', inplace=True)
        
        expected_cols = ['open_price', 'high_price', 'low_price', 'close_price', 'volume']
        for col in expected_cols:
            if col not in df.columns:
                df[col] = 0.0
        for col in expected_cols:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0.0)
                
        df.sort_index(inplace=True)
        self.market_data[symbol] = df.tail(self.max_window)
        logger.debug(f"🧮 [FeatureEngine] {symbol} 历史切片加载完毕，当前缓存 {len(self.market_data[symbol])} 根 K 线。")
        
    def apply_corporate_action(self, event: Any):
        """
        [自动复权引擎] 接收 CorporateActionEvent，对历史 K 线进行物理前复权缩放。
        防止除权除息引发的跨日跳空导致“暴跌幻觉”。
        """
        symbol = event.symbol
        if symbol not in self.market_data:
            return
            
        df = self.market_data[symbol]
        if df.empty:
            return
            
        ex_time = pd.to_datetime(event.ex_timestamp, unit='s', utc=True)
        # 仅对除权日【之前】的 K 线进行缩放
        mask = df.index < ex_time
        
        if not mask.any():
            return
            
        if event.action_type == "SPLIT":
            ratio = event.value
            if ratio <= 0: return
            
            for col in ['open_price', 'high_price', 'low_price', 'close_price']:
                df.loc[mask, col] = df.loc[mask, col] / ratio
            df.loc[mask, 'volume'] = df.loc[mask, 'volume'] * ratio
            logger.warning(f"🔄 [复权引擎] {symbol} 触发拆合股 (比例 {ratio})，已完成物理前复权缩放！")
            
        elif event.action_type == "DIVIDEND":
            # 获取除权日前的最近收盘价来计算复权乘数
            try:
                # 🌟 修复 Pylance 类型推导异常，显式提取 Series 再过滤取值
                close_series = df['close_price'][mask]
                close_before = float(close_series.iloc[-1])
                if close_before > 0:
                    multiplier = (close_before - event.value) / close_before
                    if multiplier > 0:
                        for col in ['open_price', 'high_price', 'low_price', 'close_price']:
                            df.loc[mask, col] = df.loc[mask, col] * multiplier
                        logger.warning(f"🔄 [复权引擎] {symbol} 触发派息 (${event.value})，复权乘数 {multiplier:.4f}，已完成物理前复权缩放！")
            except Exception as e:
                logger.error(f"❌ [复权引擎] 处理 {symbol} 派息复权失败: {e}")

    def push_and_extract(self, tick: StockEntity) -> Dict[str, Any]:
        """
        [流式更新]：接收最新 Tick，合成 K 线并实时提取多维特征
        """
        symbol = tick.symbol
        # 🌟 1. 修复时间黑洞，并统一转换为 UTC 绝对时间
        if isinstance(tick.timestamp, (int, float)):
            # 明确指定 unit='s' 和 utc=True
            current_time = pd.to_datetime(tick.timestamp, unit='s', utc=True)
        else:
            current_time = pd.to_datetime(tick.timestamp, utc=True)
        # 将任意 Tick 时间向下取整到 5 分钟边界
        candle_time = current_time.floor('5min')

        # 初始化历史容器
        if symbol not in self.market_data:
            self.market_data[symbol] = pd.DataFrame(
                columns=['open_price', 'high_price', 'low_price', 'close_price', 'volume']
            )
            self.market_data[symbol].index.name = 'timestamp'
            
        # 初始化当前 K 线缓存容器
        if symbol not in self.current_bars:
            self.current_bars[symbol] = None

        current_bar = self.current_bars[symbol]

        # ==========================================
        # 1. 极速 K 线合成逻辑 (Tick to K-Line with Dict)
        # ==========================================
        
        # 场景 A：如果是一根全新的 K 线（跨越了 5 分钟边界或首次运行）
        if current_bar is None or current_bar['timestamp'] != candle_time:
            
            # 如果存在上一根尚未归档的 K 线，说明它刚刚收口，将其存入历史 DataFrame
            if current_bar is not None:
                closed_time = current_bar.pop('timestamp')
                # 写入历史数据
                self.market_data[symbol].loc[closed_time] = current_bar
                
                # 内存截断保护
                if len(self.market_data[symbol]) > self.max_window:
                    self.market_data[symbol] = self.market_data[symbol].iloc[-self.max_window:]
            
            # 开启并初始化一根新的 5 分钟 K 线缓存
            self.current_bars[symbol] = {
                'timestamp': candle_time,
                'open_price': float(tick.price),
                'high_price': float(tick.price),
                'low_price': float(tick.price),
                'close_price': float(tick.price),
                'volume': float(tick.volume)
            }
            
        # 场景 B：仍在当前的 5 分钟 K 线周期内
        else:
            # 🚨 核心优化：完全抛弃 df.at，使用 O(1) 复杂度的字典进行内存刷新
            current_bar = self.current_bars[symbol]
            if current_bar is not None:
                current_bar['high_price'] = max(current_bar['high_price'], float(tick.price))
                current_bar['low_price'] = min(current_bar['low_price'], float(tick.price))
                current_bar['close_price'] = float(tick.price)
                current_bar['volume'] += float(tick.volume)
            else:
                logger.error(f"[FeatureEngine] 当前 K 线缓存异常: symbol={symbol}, tick={tick}")

        # ==========================================
        # 2. 拼接数据与特征计算
        # ==========================================
        
        # 复制一份当前历史数据，并将未收口的 K 线临时拼接到末尾
        # 由于最大长度只有 max_window (100)，这里的 copy 和 loc 赋值耗时在微秒级
        df_calc = self.market_data[symbol].copy()
        
        # 提取当前缓存中的数据用于计算
        calc_bar = self.current_bars[symbol]
        if calc_bar is None:
            logger.error(f"[FeatureEngine] 当前 K 线缓存异常: symbol={symbol}, tick={tick}")
            return {}
        calc_bar = calc_bar.copy()
        c_time = calc_bar.pop('timestamp')
        df_calc.loc[c_time] = calc_bar

        # 传入带有最新 Tick 状态的完整 DataFrame 进行向量化特征提取
        return self._calculate_features(df_calc)

    def _calculate_features(self, df: pd.DataFrame) -> Dict[str, Any]:
        """
        硬核 Pandas 向量化特征计算。
        """
        # 🌟 再次防御：如果 DataFrame 还是因为某些极端原因没有 close_price，返回空字典而非崩溃
        if 'close_price' not in df.columns or len(df) < 20:
            return {}

        close = df['close_price']
        
        # ==========================================
        # 📊 特征 1：趋势均线系 (Moving Averages)
        # ==========================================
        ma5 = close.rolling(window=5).mean().iloc[-1]
        ma20 = close.rolling(window=20).mean().iloc[-1]
        
        # ==========================================
        # 📊 特征 2：MACD 动量反转系 (12, 26, 9)
        # ==========================================
        exp1 = close.ewm(span=12, adjust=False).mean()
        exp2 = close.ewm(span=26, adjust=False).mean()
        macd_line = exp1 - exp2
        signal_line = macd_line.ewm(span=9, adjust=False).mean()
        macd_hist = macd_line - signal_line

        # ==========================================
        # 📊 特征 3：RSI 超买超卖系 (14)
        # ==========================================
        delta = close.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        rsi_val = rsi.iloc[-1]
        
        # ==========================================
        # 📊 特征 4：高阶衍生特征 (AI 最喜欢的数据)
        # ==========================================
        # 4.1 动量刺透 (Momentum): 近 5 根 K 线的涨跌幅 %
        # 🌟 防雷：添加 close.iloc[-6] != 0 的条件，防止由于空数据导致除零异常
        if len(close) >= 6 and close.iloc[-6] != 0:
            momentum_5 = ((close.iloc[-1] - close.iloc[-6]) / close.iloc[-6] * 100)
        else:
            momentum_5 = 0.0
        
        # 4.2 波动率 (Volatility): 衡量近期震荡幅度
        returns = close.pct_change()
        volatility = returns.rolling(window=10).std().iloc[-1] * 100 
        
        # 4.3 机构量能激增比 (Volume Surge Ratio)
        # 当前量能 / 过去5根K线均量，如果是 3.0，代表量能放大了 3 倍！
        vol = df['volume']
        vol_ma5 = vol.rolling(window=5).mean().iloc[-2] # 取上一根的均量作为基准
        current_vol = vol.iloc[-1]
        volume_surge = (current_vol / vol_ma5) if pd.notna(vol_ma5) and vol_ma5 > 0 else 1.0

        # ==========================================
        # 📦 组装超级特征字典
        # ==========================================
        features = {
            "MA5": round(ma5, 3),
            "MA20": round(ma20, 3),
            "MACD_Line": round(macd_line.iloc[-1], 3),
            "MACD_Signal": round(signal_line.iloc[-1], 3),
            "MACD_Histogram": round(macd_hist.iloc[-1], 3),
            "RSI_14": round(rsi_val, 2),
            "Momentum_5_Pct": round(momentum_5, 3),
            "Volatility_10_Pct": round(volatility, 3),
            "Volume_Surge_Ratio": round(volume_surge, 2),
            "Trend_Status": "UP_TREND" if close.iloc[-1] > ma20 else "DOWN_TREND"
        }
        
        for k, v in features.items():
            if pd.isna(v):
                features[k] = 0.0

        return features