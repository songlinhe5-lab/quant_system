from datetime import datetime, timedelta, timezone
import logging
import asyncio
import os
import pandas as pd
import yfinance as yf
from typing import List, Dict, Any, Optional, cast
from src.core.utils import format_to_yf_symbol

from src.plugins.domain_events import CorporateActionEvent, HistoryDataRequestEvent, MarketHistoryEvent
from src.core.component import BaseComponent
from src.core.models import TickEvent, StockEntity, ProviderStatusEvent, ConnectionStatus

logger = logging.getLogger("YFinanceProvider")

class YFinanceMarketProvider(BaseComponent):
    """
    📡 雅虎全能数据源 (兜底之王 - 智能防弹解析版 v2.2)
    特性: 
    1. 彻底解决 yfinance download 带来的 MultiIndex 列名异常。
    2. 解决 Ticker.history 遭遇限流时引发的 NoneType subscriptable 崩溃。
    3. 修复同名列导致 Series 无法强转 float 的极端 Bug。
    4. 植入本地生物钟，盘外时间自动休眠，防死水行情与防 IP 封禁。
    5. 🌟 精准时间对齐：兜底轮询提取数据的真实发生时间，防止特征引擎产生时间错觉。
    6. 🌟 核心修复：引入全局异步锁 (_yf_lock)，杜绝 yfinance 并发下载时发生的跨线程数据污染！
    7. 🌟 核心修复：重构历史 K 线 period 估算算法，彻底绕过 yfinance 的 API 时间跨度限制陷阱。
    """
    plugin_id = "YFinanceMarketProvider"
    
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("YFinanceMarketProvider", {})
        self.poll_interval = config.get("poll_interval", 10.0) # 兜底时轮询频率
        self.subscribed_symbols = set()
        self.running = False
        self.polling_task = None
        self._corporate_scanner_task = None # 🌟 独立除权除息雷达
        self.processed_actions = set()      # 🌟 防止重复发送复权事件
        self._yf_lock = asyncio.Lock()      # 🌟 救命神器：雅虎 API 串行锁
        # 🌟 核心物理降温装甲：设置最大并发数为 2。
        # 保护单核/双核 VPS 不被 Pandas 瞬间压垮，消除惊群效应！
        self._history_semaphore = asyncio.Semaphore(2)
        # 🌟 核心新增：历史预热请求防抖冷却字典 {symbol: last_request_timestamp}
        self._history_request_cooldown: Dict[str, float] = {}
        
    async def startup(self):
        self.running = True
        logger.info("📡 YFinance 历史引擎与兜底轮询模块已就绪。")
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, source_plugin="YFinanceMarketProvider",
            provider_name="YFinanceMarketProvider", status=ConnectionStatus.CONNECTED
        ))
        
        self.event_bus.subscribe(HistoryDataRequestEvent, self.on_history_request)
        
        if not self._corporate_scanner_task or self._corporate_scanner_task.done():
            self._corporate_scanner_task = asyncio.create_task(self._corporate_action_scanner_loop())

    async def shutdown(self):
        self.event_bus.unsubscribe(HistoryDataRequestEvent, self.on_history_request)
        self.running = False
        if self.polling_task:
            self.polling_task.cancel()
        if self._corporate_scanner_task:
            self._corporate_scanner_task.cancel()
            
    # ==========================================
    # 🧠 内部算法：智能 API 跨度推算
    # ==========================================
    def _get_safe_period(self, interval: str, limit: int) -> str:
        """
        基于 yfinance 限制与收敛测试结论，动态推算最优 period。
        旨在解决“跨度太小拿不到足够 K 线”和“跨度太大导致 API 被封”的矛盾。
        """
        # 强制收敛底线：250 根
        safe_limit = max(limit, 250)
        
        if interval == "1m":
            # 1m 极其特殊：yfinance 强制限制只能拉最近 7 天
            return "7d"
        
        if interval.endswith("m") or interval.endswith("h"):
            # 日内分钟/小时线，yfinance 最大支持 60d
            # 5m 线 1 天约 80 根，60 天理论有 4800 根，远超 250 的安全线
            return "60d"
            
        if interval.endswith("d"):
            # 日线：1 年约 252 交易日
            # 若 limit 为 250，拉 1y 可能因为节假日刚好少 2 根导致收敛失败
            if safe_limit <= 250: return "2y"
            if safe_limit <= 1200: return "5y"
            return "max"
            
        if interval.endswith("wk"):
            return "max"
            
        return "max"
            
# ==========================================
    # 🌟 核心新增：处理历史 K 线预热请求 (极速缓存增量版)
    # ==========================================
    async def on_history_request(self, event: HistoryDataRequestEvent):
        logger.debug(f"📦 [历史预热] 收到请求: {event.symbol} 时间框架: {event.timeframe} 请求量: {event.limit}")
        
        symbol = event.symbol
        # 🌟 核心防抖拦截：如果 60 秒内已经处理过该标的的历史请求，直接静默丢弃！
        now = self.context.now_ts
        last_req_time = self._history_request_cooldown.get(symbol, 0.0)
        if now - last_req_time < 60.0:
            logger.debug(f"⏳ [防抖拦截] {symbol} 在 60 秒内已处理过预热请求，直接跳过以节省算力。")
            return
    
        # 记录本次成功放行的请求时间戳
        self._history_request_cooldown[symbol] = now
        
        logger.debug(f"📦 [历史预热] 收到请求: {event.symbol} 时间框架: {event.timeframe} 请求量: {event.limit}")
        
        yf_symbol = format_to_yf_symbol(symbol)
        interval = event.timeframe.lower()
        
        # 1. 确定最终截断线 (用户需求 vs 250 根工业精度底线)
        target_limit = max(event.limit, 250)
        
        # 2. 动态获取最稳妥的 API 拉取跨度
        period = self._get_safe_period(interval, target_limit)
        
        # 🌟 核心缓存防线 1：建立本地存储路径
        cache_dir = os.path.join(os.getcwd(), "data", "kline_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cache_file = os.path.join(cache_dir, f"{yf_symbol}_{interval}.parquet")
        
        cached_df = pd.DataFrame()
        try:
            if os.path.exists(cache_file):
                cached_df = pd.read_parquet(cache_file)
        except Exception as e:
            logger.debug(f"⚠️ 读取本地缓存失败，将执行全量拉取: {e}")

        # 🌟 核心缓存防线 2：智能判断全量还是增量
        fetch_kwargs = {"period": period, "interval": interval}
        if not cached_df.empty:
            # 取本地最后一条数据的时间戳，往前推 5 天作为容错重叠区（应对财报后复权调整）
            last_date = cached_df.index[-1]
            start_date_str = (last_date - pd.Timedelta(days=5)).strftime('%Y-%m-%d')
            fetch_kwargs = {"start": start_date_str, "interval": interval}
            logger.info(f"♻️ [缓存命中] {symbol} 本地已有 {len(cached_df)} 根K线，增量拉取 {start_date_str} 至今的数据...")
        else:
            logger.info(f"📦 [全量预热] {symbol} ➔ 索要 {period} 跨度以提取最新 {target_limit} 根有效 K 线。")
            
        try:
            # 放到后台线程防止阻塞事件循环
            # 🌟 核心修复：拿到排队号码牌后，才允许进入线程池执行繁重的 Pandas 运算
            async with self._history_semaphore:
                new_df = await asyncio.to_thread(self._fetch_yfinance_history, yf_symbol, **fetch_kwargs)
            # 🌟 核心缓存防线 3：数据缝合与去重
            if new_df is not None and not new_df.empty:
                if not cached_df.empty:
                    # 拼接历史与新增数据
                    df = pd.concat([cached_df, new_df])
                    # 以 index (时间戳) 为基准去重，保留最新拉取的数据（keep='last' 确保包含最近的除权复权修复）
                    df = df[~df.index.duplicated(keep='last')]
                    df.sort_index(inplace=True)
                else:
                    df = new_df
                    
                # 将合并后的新数据静默落盘（放入独立线程，不阻塞当前流程）
                def save_cache(d):
                    try:
                        if len(d) > 5000: d = d.tail(5000) # 截断防止文件无限膨胀
                        d.to_parquet(cache_file)
                    except Exception: pass
                asyncio.create_task(asyncio.to_thread(save_cache, df.copy()))
            else:
                df = cached_df
            # 🛡️ 防御 4：增加 hasattr 检查，彻底阻绝 AttributeError
            if df is not None and hasattr(df, 'empty') and not df.empty:
                logger.debug(f"📊 [历史预热] {symbol} {period} {interval} 拉取到 {len(df)} 条数据，正在截取至 {target_limit} 条...")
                
                # 精准截取所需长度
                if len(df) > target_limit:
                    df = df.tail(target_limit)
                    
                history_data = []
                for timestamp, row in df.iterrows():
                    ts_obj = pd.to_datetime(cast(Any, timestamp))
                    history_data.append({
                        "timestamp": ts_obj.timestamp(),
                        "open": float(row['Open']),
                        "high": float(row['High']),
                        "low": float(row['Low']),
                        "close": float(row['Close']),
                        "volume": int(row['Volume'])
                    })
                
                self.event_bus.publish(MarketHistoryEvent(
                    timestamp=self.context.now_ts, 
                    source_plugin=self.plugin_id,
                    symbol=symbol, 
                    data=history_data,
                    timeframe=interval 
                ))
                logger.info(f"✅ [预热投递] {symbol} 提取成功，已向总线发送 {len(history_data)} 根 K 线。")
            else:
                logger.debug(f"ℹ️ [预热跳过] {symbol} ({yf_symbol}) 未能获取到数据，可能是盘前无成交。")
        except Exception as e:
            logger.error(f"❌ [预热失败] {symbol} 提取异常: {e}")
            
    def _fetch_yfinance_history(self, symbol, **kwargs):
        """同步执行 Yahoo 数据抓取 (包含跳空断层防范)"""
        try:
            ticker = yf.Ticker(symbol)
            kwargs['prepost'] = True
            # 🌟 prepost=True 防盘前盘后跳空导致 RSI 失真
            df = ticker.history(**kwargs)
            # 🛡️ 防御 3：确保始终返回合法的 DataFrame
            return df if df is not None else pd.DataFrame()
        except Exception:
            return None
            
    # ==========================================
    # 🧹 核心清洗黑科技：物理隔离提取
    # ==========================================
    def _extract_ticker_data(self, df: Optional[pd.DataFrame], ticker: str, limit: int) -> List[Dict[str, Any]]:
        """
        从 yfinance 返回的 DataFrame 中精准剥离特定标的的数据。
        """
        if df is None or df.empty: return []
        
        try:
            if isinstance(df.columns, pd.MultiIndex):
                if ticker in df.columns.get_level_values(1):
                    extracted = df.xs(ticker, axis=1, level=1)
                    sub_df = extracted.to_frame() if isinstance(extracted, pd.Series) else extracted
                else:
                    return []
            else:
                sub_df = df

            sub_df = sub_df.copy()
            sub_df.columns = [str(c).lower().replace(' ', '_') for c in sub_df.columns]
            
            target_close = 'close'
            if 'close' not in sub_df.columns and 'adj_close' in sub_df.columns:
                target_close = 'adj_close'

            records = []
            for raw_ts, row in sub_df.tail(limit).iterrows():
                if pd.isna(row.get(target_close)): continue
                
                close_val = float(row[target_close])
                if close_val <= 0: continue
                
                records.append({
                    "timestamp": pd.to_datetime(str(raw_ts)).timestamp(),
                    "open_price": float(row.get('open', close_val)),
                    "high_price": float(row.get('high', close_val)),
                    "low_price": float(row.get('low', close_val)),
                    "close_price": close_val,
                    "volume": int(row.get('volume', 0))
                })
            return records
        except Exception as e:
            logger.error(f"⚠️ [提取异常] 剥离 {ticker} 数据失败: {e}")
            return []
            
    # ==========================================
    # 🕒 市场生物钟判定
    # ==========================================
    def _is_market_open(self, symbol: str) -> bool:
        """极简市场时间过滤器，防止盘外时间无限请求死水行情"""
        tz_utc_8 = timezone(timedelta(hours=8)) 
        now = datetime.now(tz_utc_8)
        
        if now.weekday() >= 5: 
            return False
            
        hm = now.hour * 100 + now.minute
        
        if symbol.startswith("US."):
            return hm >= 2130 or hm <= 500
        elif symbol.startswith("HK."):
            return (930 <= hm <= 1215) or (1300 <= hm <= 1615)
            
        return True

    # ==========================================
    # 历史数据核心能力 (IHistoricalProvider)
    # ==========================================
    async def fetch_history(self, symbol: str, timeframe: str, limit: int) -> List[Dict[str, Any]]:        
        """
        🌟 优化：对齐预热逻辑，根据 limit 动态计算最优拉取跨度。
        """
        logger.debug(f"📦 [历史提取] 请求: {symbol} 时间框架: {timeframe} 请求量: {limit}")
        
        tf_map = {"1M": "1m", "5M": "5m", "15M": "15m", "30M": "30m", "60M": "60m", "1D": "1d"}
        yf_interval = tf_map.get(timeframe.upper(), "1d")
        yf_symbol = format_to_yf_symbol(symbol)
        
        # 🌟 对齐智能跨度计算逻辑
        period = self._get_safe_period(yf_interval, limit)

        try:
            async with self._yf_lock:
                df = await asyncio.to_thread(lambda: yf.download(
                    tickers=yf_symbol, period=period, interval=yf_interval, 
                    progress=False, auto_adjust=True, group_by='ticker', prepost=True
                ))
            
            return self._extract_ticker_data(df, yf_symbol, limit)
        except Exception as e:
            logger.error(f"❌ YFinance 拉取历史失败 ({symbol}): {e}")
            return []

    # ==========================================
    # 轮询兜底能力 (IStreamingProvider)
    # ==========================================
    async def subscribe(self, symbols: List[str]):
        self.subscribed_symbols = set(symbols)
        if not self.subscribed_symbols:
            return
            
        if not self.polling_task or self.polling_task.done():
            self.polling_task = asyncio.create_task(self._polling_loop())
            
    async def unsubscribe(self, symbols: List[str]):
        self.subscribed_symbols -= set(symbols)
        if self.polling_task and not self.subscribed_symbols:
            self.polling_task.cancel()
            self.polling_task = None

    # ==========================================
    # 🏢 自动除权除息雷达 (Corporate Actions Scanner)
    # ==========================================
    async def _corporate_action_scanner_loop(self):
        logger.info("🔍 [复权雷达] 自动除权除息侦测引擎已点火...")
        await asyncio.sleep(15) 
        while self.running:
            if not self.subscribed_symbols:
                await asyncio.sleep(60); continue
            try:
                for symbol in list(self.subscribed_symbols):
                    if not self.running: break
                    yf_symbol = format_to_yf_symbol(symbol)
                    
                    async with self._yf_lock:
                        actions = await asyncio.to_thread(lambda: yf.Ticker(yf_symbol).actions)
                        
                    if actions is not None and not actions.empty:
                        now_utc = pd.Timestamp.now(tz='UTC')
                        recent = actions[actions.index > (now_utc - pd.Timedelta(days=5))]
                        for idx, row in recent.iterrows():
                            ex_ts = pd.Timestamp(cast(Any, idx)).timestamp()
                            div = float(row.get('Dividends', 0.0))
                            if div > 0:
                                aid = f"{symbol}_DIV_{ex_ts}"
                                if aid not in self.processed_actions:
                                    self.processed_actions.add(aid)
                                    self.event_bus.publish(CorporateActionEvent(
                                        timestamp=self.context.now_ts, symbol=symbol, action_type="DIVIDEND", value=div, ex_timestamp=ex_ts
                                    ))
                            split = float(row.get('Stock Splits', 0.0))
                            if split > 0:
                                aid = f"{symbol}_SPLIT_{ex_ts}"
                                if aid not in self.processed_actions:
                                    self.processed_actions.add(aid)
                                    self.event_bus.publish(CorporateActionEvent(
                                        timestamp=self.context.now_ts, symbol=symbol, action_type="SPLIT", value=split, ex_timestamp=ex_ts
                                    ))
                    await asyncio.sleep(2.0)
            except Exception as e:
                logger.error(f"❌ [复权雷达] 扫描异常: {e}")
            await asyncio.sleep(21600)

    async def _polling_loop(self):
        while self.running and self.subscribed_symbols:
            for symbol in list(self.subscribed_symbols):
                if not self._is_market_open(symbol):
                    continue
                
                try:
                    yf_symbol = format_to_yf_symbol(symbol)
                    
                    async with self._yf_lock:
                        df = await asyncio.to_thread(lambda: yf.download(
                            tickers=yf_symbol, period="5d", interval="1m", 
                            progress=False, auto_adjust=True, prepost=True
                        ))
                        
                    data_list = self._extract_ticker_data(df, yf_symbol, 1)
                    if data_list:
                        latest = data_list[0]
                        entity = StockEntity(
                            symbol=symbol, price=latest['close_price'],
                            volume=latest['volume'], timestamp=latest['timestamp'],
                            engine="YFinanceFallback"
                        )
                        self.event_bus.publish(TickEvent(
                            timestamp=self.context.now_ts, source_plugin="YFinanceMarketProvider", entity=entity
                        ))
                except Exception:
                    pass
            await asyncio.sleep(self.poll_interval)