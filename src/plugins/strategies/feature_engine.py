import logging
import pandas as pd
import numpy as np
import pandas_ta as ta
from typing import Dict, List, Any, Optional

# 假设这个实体在您的系统中
from src.core.models import StockEntity

logger = logging.getLogger("FeatureEngine")

class FeatureEngine:
    """
    🧠 流式特征计算引擎 (Streaming Feature Engine)
    职责：接收 Tick，极速合成 K 线，并利用 pandas_ta 进行高精度、抗异常的特征计算。
    核心修复：
    1. 引入 MA50, MA200 长期生命线。
    2. 严格界定 STRONG_UP_TREND, WEAK_BOUNCE (死猫反弹), DOWN_TREND。
    """
    def __init__(self, max_window: int = 300, timeframe: str = "5min"):
        # 🌟 强力约束：为保证 RSI/MACD 平滑收敛，缓存窗口必须大于 250
        self.max_window = max(max_window, 300) 
        # 🌟 动态周期：将传入的 "1d", "15m" 等格式转为 pandas 支持的 "1D", "15min"
        self.timeframe = self._normalize_timeframe(timeframe)
        
        self.market_data: Dict[str, pd.DataFrame] = {}
        self.current_bars: Dict[str, Optional[Dict[str, Any]]] = {}

    def _normalize_timeframe(self, tf: str) -> str:
        """将通用周期缩写转为 pandas floor 支持的 Offset Aliases"""
        tf = tf.lower()
        if tf.endswith('m') and not tf.endswith('min'):
            return tf.replace('m', 'min')
        if tf.endswith('h'):
            return tf.upper() # '1h' -> '1H'
        if tf.endswith('d'):
            return tf.upper() # '1d' -> '1D'
        return tf

    def bulk_load(self, symbol: str, history_data: List[Dict[str, Any]]):
        """
        [记忆重载]：将网关拉取的历史数据转换为内部 DataFrame
        """
        if not history_data:
            return
        
        # 🌟 核心截断防线：不管上游传过来 5000 根还是 10000 根 K 线，
        # 内存里只保留满足指标计算所需的最新窗口数量（例如 250 根）！
        max_required = 250
        
        if len(history_data) > max_required:
            history_data = history_data[-max_required:]
        
        for bar in history_data:
            # 兼容各种上游 API 传来的古怪时间键名
            ts = bar.get('timestamp') or bar.get('time') or bar.get('Date') or bar.get('date')
            if ts:
                bar['timestamp'] = ts
            
        df = pd.DataFrame(history_data)
        
        column_mapping = {
            'close': 'close_price', 'open': 'open_price', 
            'high': 'high_price', 'low': 'low_price',
            'Close': 'close_price', 'Open': 'open_price', 
            'High': 'high_price', 'Low': 'low_price'
        }
        df.rename(columns=column_mapping, inplace=True)
        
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
        """
        symbol = event.symbol
        if symbol not in self.market_data:
            return
            
        df = self.market_data[symbol]
        if df.empty:
            return
            
        ex_time = pd.to_datetime(event.ex_timestamp, unit='s', utc=True)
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
            try:
                close_series = df['close_price'][mask]
                close_before = float(close_series.iloc[-1])
                if close_before > 0:
                    multiplier = (close_before - event.value) / close_before
                    if multiplier > 0:
                        for col in ['open_price', 'high_price', 'low_price', 'close_price']:
                            df.loc[mask, col] = df.loc[mask, col] * multiplier
                        logger.warning(f"🔄 [复权引擎] {symbol} 触发派息 (${event.value})，复权乘数 {multiplier:.4f}，已完成前复权！")
            except Exception as e:
                logger.error(f"❌ [复权引擎] 处理 {symbol} 派息复权失败: {e}")

    def push_and_extract(self, tick: StockEntity) -> Dict[str, Any]:
        """
        [流式更新]：接收最新 Tick，合成 K 线并实时提取多维特征
        """
        symbol = tick.symbol
        
        if isinstance(tick.timestamp, (int, float)):
            current_time = pd.to_datetime(tick.timestamp, unit='s', utc=True)
        else:
            current_time = pd.to_datetime(tick.timestamp, utc=True)
            
        # 🌟 修复：不再写死 5min，将任意 Tick 时间向下取整到配置的 K 线边界 (如 5min, 1D, 1H)
        candle_time = current_time.floor(self.timeframe)

        if symbol not in self.market_data:
            self.market_data[symbol] = pd.DataFrame(
                columns=['open_price', 'high_price', 'low_price', 'close_price', 'volume']
            )
            self.market_data[symbol].index.name = 'timestamp'
            
        if symbol not in self.current_bars:
            self.current_bars[symbol] = None

        current_bar = self.current_bars[symbol]

        # ==========================================
        # 1. 极速 K 线合成逻辑
        # ==========================================
        # 场景 A：如果是一根全新的 K 线（跨越了设定的周期边界或首次运行）
        if current_bar is None or current_bar.get('timestamp') != candle_time:
            if current_bar is not None:
                closed_time = current_bar.pop('timestamp')
                self.market_data[symbol].loc[closed_time] = current_bar
                
                if len(self.market_data[symbol]) > self.max_window:
                    self.market_data[symbol] = self.market_data[symbol].iloc[-self.max_window:]
            
            # 开启并初始化一根新周期的 K 线缓存
            self.current_bars[symbol] = {
                'timestamp': candle_time,
                'open_price': float(tick.price),
                'high_price': float(tick.price),
                'low_price': float(tick.price),
                'close_price': float(tick.price),
                'volume': float(tick.volume)
            }
        else:
            # 场景 B：仍在当前的 K 线周期内，刷新 OHLC 极值
            if current_bar is not None:
                current_bar['high_price'] = max(current_bar['high_price'], float(tick.price))
                current_bar['low_price'] = min(current_bar['low_price'], float(tick.price))
                current_bar['close_price'] = float(tick.price)
                current_bar['volume'] += float(tick.volume)

        # ==========================================
        # 2. 拼接数据与调用计算
        # ==========================================
        df_calc = self.market_data[symbol].copy()
        
        calc_bar = self.current_bars[symbol]
        if calc_bar is None:
            return {}
            
        calc_bar_copy = calc_bar.copy()
        c_time = calc_bar_copy.pop('timestamp')
        df_calc.loc[c_time] = calc_bar_copy

        return self._calculate_features(symbol, df_calc)

    def _calculate_features(self, symbol: str, df: pd.DataFrame) -> Dict[str, Any]:
        """
        🚀 硬核工业级 Pandas 向量化特征计算 (宁缺毋滥绝对防线版)
        """
        # 🚨 长度防线：不足 250 强制阻断，防范 Wilder's RMA 平滑失真
        if 'close_price' not in df.columns or len(df) < 250:
            logger.debug(f"⏳ [特征引擎] {symbol} K线深度不足 ({len(df)}/250)，挂起计算以防指标失真误导 AI。")
            return {}

        # 🚨 污染防线：彻底洗掉隐藏的 0.0 诱空陷阱
        # 将 0.0 视为 NaN 异常，先向前填充，若开头就是缺失，再向后填充
        df['close_price'] = df['close_price'].replace(0.0, np.nan)
        df['close_price'] = df['close_price'].ffill().bfill()
        
        # 如果连 bfill 都救不活（比如整列全坏了），直接物理切断
        if df['close_price'].isna().any() or (df['close_price'] <= 0.0).any():
            logger.warning(f"🚨 [极端污染拦截] {symbol} 价格序列中惊现无法修复的异常空洞！已强行挂起 AI 决策。")
            return {}
            
        close = df['close_price']
        vol = df['volume']
        
        try:
            # ==========================================
            # 📊 调用 pandas_ta 工业库全量计算
            # ==========================================
            sma5_series = ta.sma(close, length=5) # type: ignore
            sma20_series = ta.sma(close, length=20) # type: ignore
            # 🌟 新增：长期生命线
            sma50_series = ta.sma(close, length=50) # type: ignore
            sma200_series = ta.sma(close, length=200) # type: ignore
            rsi_series = ta.rsi(close, length=14) # type: ignore
            macd_df = ta.macd(close, fast=12, slow=26, signal=9) # type: ignore
            
            # 验证底层库是否计算崩溃返回了 None
            if sma5_series is None or sma200_series is None or rsi_series is None or macd_df is None or macd_df.empty:
                logger.error(f"❌ [运算崩溃] {symbol} pandas_ta 底层 C 库未返回有效指标，强制熔断！")
                return {}

            # 提取最新 K 线的指标值
            ma5 = sma5_series.iloc[-1]
            ma20 = sma20_series.iloc[-1]
            ma50 = float(sma50_series.iloc[-1])
            ma200 = float(sma200_series.iloc[-1])
            rsi_val = rsi_series.iloc[-1]
            
            macd_line = macd_df.iloc[:, 0].iloc[-1]
            macd_hist = macd_df.iloc[:, 1].iloc[-1]
            signal_line = macd_df.iloc[:, 2].iloc[-1]

            curr_price = float(close.iloc[-1])
            
            # 🚨 多时间框架层级趋势判定 (MTF Hierarchy)
            if curr_price > ma20 and ma20 > ma50 and ma50 > ma200:
                trend_status = "STRONG_UP_TREND"
            elif curr_price > ma20 and (ma20 < ma50 or ma50 < ma200):
                trend_status = "WEAK_BOUNCE" # 死猫反弹
            elif curr_price < ma20 and ma20 < ma50 and ma50 < ma200:
                trend_status = "DOWN_TREND"
            else:
                trend_status = "SIDEWAYS_CHOP"

            momentum_5 = ((close.iloc[-1] - close.iloc[-6]) / close.iloc[-6] * 100) if close.iloc[-6] != 0 else 0.0
            volatility = close.pct_change().fillna(0.0).rolling(window=10).std().iloc[-1] * 100 
            
            vol_ma5 = ta.sma(vol, length=5).iloc[-2] if len(vol) >= 6 else 1.0 # type: ignore
            volume_surge = (vol.iloc[-1] / vol_ma5) if pd.notna(vol_ma5) and vol_ma5 > 0 else 1.0

            return {
                "current_price": curr_price,
                "MA5": round(ma5, 3),
                "MA20": round(ma20, 3),
                "MA50": round(ma50, 3),
                "MA200": round(ma200, 3),
                "MACD_Line": round(macd_line, 3),
                "MACD_Signal": round(signal_line, 3),
                "MACD_Histogram": round(macd_hist, 3),
                "RSI_14": round(rsi_val, 2),
                "Momentum_5_Pct": round(momentum_5, 3),
                "Volatility_10_Pct": round(volatility, 3),
                "Volume_Surge_Ratio": round(volume_surge, 2),
                "Trend_Status": trend_status
            }
            
            return features
            
        except Exception as e:
            logger.error(f"❌ [特征引擎] {symbol} 计算全链路崩溃: {e}", exc_info=True)
            return {}