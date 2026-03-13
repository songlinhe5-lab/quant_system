from datetime import datetime, timedelta, timezone
import logging
import asyncio
import pandas as pd
import yfinance as yf
from typing import List, Dict, Any

from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus

logger = logging.getLogger("YFinanceProvider")

class YFinanceMarketProvider(BaseComponent):
    """
    雅虎全能数据源 (兜底之王 - 智能防弹解析版 v2.1)
    特性: 
    1. 彻底解决 yfinance download 带来的 MultiIndex 列名异常。
    2. 解决 Ticker.history 遭遇限流时引发的 NoneType subscriptable 崩溃。
    3. 修复同名列导致 Series 无法强转 float 的极端 Bug。
    4. 植入本地生物钟，盘外时间自动休眠，防死水行情与防 IP 封禁。
    5. 🌟 修复开盘 15 分钟内获取 "1d" 数据导致的 delisted 报错误判。
    """
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("YFinanceMarketProvider", {})
        self.poll_interval = config.get("poll_interval", 10.0) # 兜底时轮询频率
        self.subscribed_symbols = set()
        self.running = False
        self.polling_task = None

    async def startup(self):
        self.running = True
        logger.info("📡 YFinance 历史引擎与兜底轮询模块已就绪。")
        # 由于它是兜底，默认认为它是连通的 (REST API 没有状态)
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, source_plugin="YFinanceMarketProvider",
            provider_name="YFinanceMarketProvider", status=ConnectionStatus.CONNECTED
        ))

    async def shutdown(self):
        self.running = False
        if self.polling_task:
            self.polling_task.cancel()
            
    # ==========================================
    # 🕒 市场生物钟判定
    # ==========================================
    def _is_market_open(self, symbol: str) -> bool:
        """极简市场时间过滤器，防止盘外时间无限请求死水行情"""
        tz_utc_8 = timezone(timedelta(hours=8)) # 以北京时间为准
        now = datetime.now(tz_utc_8)
        
        # 周末不开盘 (暂时忽略调休与法定节假日)
        if now.weekday() >= 5: 
            return False
            
        hm = now.hour * 100 + now.minute
        
        if symbol.startswith("US."):
            # 美股交易时间：北京时间 21:30 - 次日 04:00 (夏) 或 22:30 - 次日 05:00 (冬)
            # 宽泛囊括盘前盘后核心时段，跨夜比较用 OR
            return hm >= 2130 or hm <= 500
            
        elif symbol.startswith("HK."):
            # 港股交易时间：北京时间 09:30 - 12:00, 13:00 - 16:00
            # 放宽几分钟吸收盘后竞价数据
            return (930 <= hm <= 1215) or (1300 <= hm <= 1615)
            
        return True

    # ==========================================
    # 历史数据核心能力 (IHistoricalProvider)
    # ==========================================
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:
        tf_map = {"1M": "1m", "5M": "5m", "15M": "15m", "30M": "30m", "60M": "60m", "1D": "1d"}
        yf_interval = tf_map.get(timeframe.upper(), "1d")
        
        yf_symbol = symbol.split(".")[-1] if symbol.startswith("US.") else f"{symbol.split('.')[-1].lstrip('0').zfill(4)}.HK"
        # 🌟 核心防雷：Yahoo API 强制规定 1分钟线最多只能拉最近 7 天，否则报错
        if yf_interval == "1m":
            period = "7d"
        elif "m" in yf_interval:
            period = "60d"
        else:
            period = "1y"

        try:
            # 🌟 修复：换回具备底层防崩溃重试机制的 yf.download
            def _fetch_data():
                return yf.download(tickers=yf_symbol, period=period, interval=yf_interval, progress=False)
                
            df = await asyncio.to_thread(_fetch_data)
            
            if df is None or df.empty: return []

            # 🌟 终极防弹解析：动态寻找真正的列名层级，彻底消灭 KeyError
            if isinstance(df.columns, pd.MultiIndex):
                level_0 = [str(c).lower() for c in df.columns.get_level_values(0)]
                level_1 = [str(c).lower() for c in df.columns.get_level_values(1)]
                
                # 动态嗅探 'close' 到底藏在哪一层
                if 'close' in level_0:
                    df.columns = df.columns.get_level_values(0)
                elif 'close' in level_1:
                    df.columns = df.columns.get_level_values(1)
                else:
                    # 如果找不到，强行拍平为元组的最后项
                    df.columns = [col[-1] for col in df.columns]
                
            # 强制全部转为小写，完美对接我们系统的 'open', 'high' 等取值逻辑
            df.columns = [str(c).lower() for c in df.columns]
            
            records = []
            for raw_ts, row in df.tail(limit).iterrows():
                # 显式转换为 pd.Timestamp，确保类型兼容
                ts = pd.to_datetime(str(raw_ts))
                # 🌟 终极防弹提取：应对重复列名导致的 Series 返回异常
                def _get(key, default_val=0.0):
                    val = row.get(key, default_val)
                    if isinstance(val, pd.Series): 
                        val = val.iloc[0] # 强制提取第一个标量
                    return float(val) if pd.notna(val) else float(default_val)

                close_price = _get('close', 0.0)
                records.append({
                    "timestamp": ts.timestamp() if pd.notna(ts) else 0.0,
                    "open_price": _get('open', close_price), 
                    "high_price": _get('high', close_price),
                    "low_price": _get('low', close_price),
                    "close_price": close_price,
                    "volume": int(_get('volume', 0))
                })
            logger.debug(f"✅ YFinance 成功拉取 {symbol} 的 {len(records)} 根 {timeframe} 历史K线。")
            return records
        except Exception as e:
            logger.error(f"❌ YFinance 拉取历史失败 ({symbol}): {e}")
            return []

    # ==========================================
    # 轮询兜底能力 (IStreamingProvider)
    # ==========================================
    async def subscribe(self, symbols: List[str]):
        """接管网关分发的兜底流量"""
        self.subscribed_symbols = set(symbols)
        if not self.subscribed_symbols:
            return
            
        if not self.polling_task or self.polling_task.done():
            self.polling_task = asyncio.create_task(self._polling_loop())
            
    async def unsubscribe(self, symbols: List[str]):
        """取消订阅"""
        self.subscribed_symbols -= set(symbols)
        if self.polling_task and not self.subscribed_symbols:
            self.polling_task.cancel()
            self.polling_task = None


    async def _polling_loop(self):
        while self.running and self.subscribed_symbols:
            for symbol in list(self.subscribed_symbols):
                # 🌟 核心拦截：盘外时间直接静默跳过，保护 API 并过滤死水行情
                if not self._is_market_open(symbol):
                    continue
                
                try:
                    yf_symbol = symbol.split(".")[-1] if symbol.startswith("US.") else f"{symbol.split('.')[-1].lstrip('0').zfill(4)}.HK"
                    
                    def _fetch_snap():
                        # 🌟 核心防雷：将 period="1d" 改为 "5d"
                        # 防止由于港股 15 分钟延迟导致在 09:30-09:45 期间无今天数据，被误判为退市 (delisted) 崩溃
                        return yf.download(tickers=yf_symbol, period="5d", interval="1m", progress=False)
                        
                    data = await asyncio.to_thread(_fetch_snap)
                    
                    if data is not None and not data.empty:
                        # 共享相同的智能嗅探拍平逻辑
                        if isinstance(data.columns, pd.MultiIndex):
                            level_0 = [str(c).lower() for c in data.columns.get_level_values(0)]
                            level_1 = [str(c).lower() for c in data.columns.get_level_values(1)]
                            if 'close' in level_0:
                                data.columns = data.columns.get_level_values(0)
                            elif 'close' in level_1:
                                data.columns = data.columns.get_level_values(1)
                            else:
                                data.columns = [col[-1] for col in data.columns]
                                
                        data.columns = [str(c).lower() for c in data.columns]
                        
                        # 🌟 提取最新一行数据及其真实时间戳
                        latest_timestamp = data.index[-1]
                        latest = data.iloc[-1]
                        
                        # 安全解析时间戳为 Unix Float
                        real_ts = self.context.now_ts
                        if pd.notna(latest_timestamp):
                            real_ts = pd.to_datetime(str(latest_timestamp)).timestamp()
                            
                        # 🌟 轮询引擎也同步应用防弹提取器
                        def _get(key, default_val=0.0):
                            val = latest.get(key, default_val)
                            if isinstance(val, pd.Series): val = val.iloc[0]
                            return float(val) if pd.notna(val) else float(default_val)
                        
                        close_price = _get('close', 0.0)
                        vol = int(latest.get('volume', 0))
                        
                        if close_price > 0:
                            entity = StockEntity(
                                symbol=symbol,
                                price=close_price,
                                volume=vol,
                                timestamp=real_ts,
                                engine="YFinanceFallback"
                            )
                            self.event_bus.publish(TickEvent(
                                timestamp=self.context.now_ts, source_plugin="YFinanceMarketProvider", entity=entity
                            ))
                except Exception:
                    # 轮询探测的异常静默放过，避免刷屏
                    pass
            await asyncio.sleep(self.poll_interval)