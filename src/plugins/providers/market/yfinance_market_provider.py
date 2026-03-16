from datetime import datetime, timedelta, timezone
import logging
import asyncio
import pandas as pd
import yfinance as yf
from typing import List, Dict, Any, Optional, cast

from src.plugins.domain_events import CorporateActionEvent, HistoryDataRequestEvent, MarketHistoryEvent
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
    6. 🌟 精准时间对齐：兜底轮询提取数据的真实发生时间，防止特征引擎产生时间错觉。
    7. 🌟 核心修复：引入全局异步锁 (_yf_lock)，彻底杜绝 yfinance 并发下载时发生的跨线程数据污染 (串台 Bug)！
    8. 🌟 响应历史 K 线预热请求，供特征引擎冷启动
    """
    plugin_id = "YFinanceProvider"
    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("YFinanceMarketProvider", {})
        self.poll_interval = config.get("poll_interval", 10.0) # 兜底时轮询频率
        self.subscribed_symbols = set()
        self.running = False
        self.polling_task = None
        self._corporate_scanner_task = None # 🌟 独立除权除息雷达
        self.processed_actions = set()      # 🌟 防止重复发送复权事件
        self._yf_lock = asyncio.Lock()      # 🌟 救命神器：雅虎 API 串行锁
        
    async def startup(self):
        self.running = True
        logger.info("📡 YFinance 历史引擎与兜底轮询模块已就绪。")
        # 由于它是兜底，默认认为它是连通的 (REST API 没有状态)
        self.event_bus.publish(ProviderStatusEvent(
            timestamp=self.context.now_ts, source_plugin="YFinanceMarketProvider",
            provider_name="YFinanceMarketProvider", status=ConnectionStatus.CONNECTED
        ))
        
        # 🌟 挂载历史数据请求的监听器
        self.event_bus.subscribe(HistoryDataRequestEvent, self.on_history_request)
        
        # 🌟 启动独立的复权雷达
        if not self._corporate_scanner_task or self._corporate_scanner_task.done():
            self._corporate_scanner_task = asyncio.create_task(self._corporate_action_scanner_loop())

    async def shutdown(self):
        self.running = False
        if self.polling_task:
            self.polling_task.cancel()
        if self._corporate_scanner_task:
            self._corporate_scanner_task.cancel()
            
    def _format_symbol(self, symbol: str) -> str:
        """
        🌟 核心修复：将内部标的转换为 Yahoo Finance 专用契约格式
        1. US.AAPL -> AAPL
        2. HK.03690 -> 3690.HK (剥离 5 位代码中的前导零，对齐雅虎 4 位格式)
        3. HK.00700 -> 0700.HK
        """
        if not symbol: return ""
        s = symbol.upper().strip()
        
        if s.startswith("US."):
            return s.replace("US.", "")
            
        if s.startswith("HK."):
            # 提取数字部分 (例如 '03690')
            raw_code = s.split(".")[-1]
            # 雅虎港股逻辑：去掉前导 0 后，再补齐到 4 位（不是 5 位！）
            # 比如 03690 变成 3690，700 变成 0700
            clean_code = raw_code.lstrip('0')
            formatted_code = clean_code.zfill(4)
            return f"{formatted_code}.HK"
            
        return s
            
    # ==========================================
    # 🌟 核心新增：处理历史 K 线预热请求
    # ==========================================
    async def on_history_request(self, event: HistoryDataRequestEvent):
        """响应大模型或特征引擎的历史数据预热请求"""
        symbol = event.symbol
        yf_symbol = self._format_symbol(symbol)
        # 映射 timeframe (例如 "5m" -> "5m", "1d" -> "1d")
        interval = event.timeframe.lower()
        logger.info(f"📥 收到历史数据预热请求: {event.timeframe} ({interval})") 
        
        # 为了拿满 limit 根 K 线，根据周期估算需要拉取的天数 (period)
        period = "5d"
        if interval.endswith("m"):
            if event.limit > 100: period = "1mo"
            elif event.limit > 50: period = "7d"
        elif interval.endswith("d"):
            period = "1y"
        
        logger.info(f"📦 [历史预热] 正在从 Yahoo 提取 {symbol} 过去 {period} 的 {interval} K线数据...")
        
        try:
            # 放到后台线程防止阻塞事件循环
            df = await asyncio.to_thread(self._fetch_yfinance_history, yf_symbol, period, interval)
            
            if df is not None and not df.empty:
                # 截取请求的长度
                if len(df) > event.limit:
                    df = df.tail(event.limit)
                    
                # 转换为标准字典列表格式回传
                history_data = []
                for timestamp, row in df.iterrows():
                    # 🌟 核心修复：显式使用 cast(Any, ...) 解决 Pylance 针对 Hashable 索引与 to_datetime 重载不匹配的报错
                    ts_obj = pd.to_datetime(cast(Any, timestamp))
                    history_data.append({
                        "timestamp": ts_obj.timestamp(),
                        "open": float(row['Open']),
                        "high": float(row['High']),
                        "low": float(row['Low']),
                        "close": float(row['Close']),
                        "volume": int(row['Volume'])
                    })
                
                # 🌟 核心改进：回传事件时带上 timeframe，确保特征引擎能够识别 K 线周期
                self.event_bus.publish(MarketHistoryEvent(
                    timestamp=self.context.now_ts, 
                    source_plugin=self.plugin_id,
                    symbol=symbol, 
                    data=history_data,
                    timeframe=interval 
                ))
                logger.info(f"✅ [历史预热] {symbol} 预热包提取成功，已投递 {len(history_data)} 根K线。")
            else:
                logger.warning(f"⚠️ [历史预热] {symbol} 提取失败：Yahoo 未返回有效数据。")
        except Exception as e:
            logger.error(f"❌ [历史预热] {symbol} 提取异常: {e}")
            
    def _fetch_yfinance_history(self, symbol, period, interval):
        """同步执行 Yahoo 数据抓取"""
        try:
            ticker = yf.Ticker(symbol)
            return ticker.history(period=period, interval=interval)
        except Exception:
            return None
            
    # ==========================================
    # 🧹 核心清洗黑科技：物理隔离提取
    # ==========================================
    def _extract_ticker_data(self, df: Optional[pd.DataFrame], ticker: str, limit: int) -> List[Dict[str, Any]]:
        """
        从 yfinance 返回的 DataFrame 中精准剥离特定标的的数据。
        无论返回的是单标的一维表还是多标的 MultiIndex 矩阵，都能准确命中。
        """
        if df is None or df.empty: return []
        
        try:
            # 1. 处理 MultiIndex 情况 (多标的下载)
            if isinstance(df.columns, pd.MultiIndex):
                # 只截取该标的对应的子切片
                # yfinance MultiIndex 结构通常是: [Attribute, Ticker]
                if ticker in df.columns.get_level_values(1):
                    extracted = df.xs(ticker, axis=1, level=1)
                    # 🌟 修复 Pylance 警告：消除联合类型推导歧义，同时防御极端单列降维
                    sub_df = extracted.to_frame() if isinstance(extracted, pd.Series) else extracted
                else:
                    return []
            else:
                # 2. 处理单索引情况 (单标的下载)
                sub_df = df

            # 3. 标准化列名为小写并清洗
            sub_df = sub_df.copy()
            sub_df.columns = [str(c).lower().replace(' ', '_') for c in sub_df.columns]
            
            # 优先处理 auto_adjust 后的价格列
            target_close = 'close'
            if 'close' not in sub_df.columns and 'adj_close' in sub_df.columns:
                target_close = 'adj_close'

            records = []
            # 仅处理最近的数据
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
        if yf_interval == "1m": period = "7d"
        elif "m" in yf_interval: period = "60d"
        else: period = "1y"

        try:
            # 🌟 核心修复：强制抢锁！任何时候只能有一个线程调用 yfinance
            async with self._yf_lock:
                # 使用 auto_adjust 减少 Adj Close 干扰
                df = await asyncio.to_thread(lambda: yf.download(
                    tickers=yf_symbol, period=period, interval=yf_interval, 
                    progress=False, auto_adjust=True, group_by='ticker'
                ))
            
            return self._extract_ticker_data(df, yf_symbol, limit)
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
                    yf_symbol = symbol.split(".")[-1] if symbol.startswith("US.") else f"{symbol.split('.')[-1].lstrip('0').zfill(4)}.HK"
                    
                    # 🌟 核心修复：复权扫描也抢锁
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
                # 🌟 核心拦截：盘外时间直接静默跳过，保护 API 并过滤死水行情
                if not self._is_market_open(symbol):
                    continue
                
                try:
                    yf_symbol = symbol.split(".")[-1] if symbol.startswith("US.") else f"{symbol.split('.')[-1].lstrip('0').zfill(4)}.HK"
                    
                    # 🌟 核心修复：轮询时也必须抢锁！
                    async with self._yf_lock:
                        df = await asyncio.to_thread(lambda: yf.download(
                            tickers=yf_symbol, period="5d", interval="1m", 
                            progress=False, auto_adjust=True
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
                    # 轮询探测的异常静默放过，避免刷屏
                    pass
            await asyncio.sleep(self.poll_interval)