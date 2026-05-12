import logging
import pandas as pd
import numpy as np
import sqlite3
import argparse
from datetime import datetime
from pathlib import Path
from abc import ABC, abstractmethod
from finvizfinance.screener.valuation import Valuation
from finvizfinance.screener.financial import Financial
import yaml
import time

# 配置日志
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
LOG_FILE = PROJECT_ROOT / "logs" / "screener.log"
DB_DIR = PROJECT_ROOT / "data"
LOG_FILE.parent.mkdir(exist_ok=True)
DB_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - [%(name)s] %(message)s',
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()]
)

# ==========================================
# 🗄️ 存储层：交易信号仓储模式 (Repository Pattern)
# ==========================================

class TradeRepository(ABC):
    """交易信号持久化接口"""
    @abstractmethod
    def save_signals(self, df: pd.DataFrame, strategy_name: str) -> bool:
        pass

class SQLiteTradeRepository(TradeRepository):
    """SQLite 本地实现"""
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS daily_screener_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                trade_date DATE,
                exchange TEXT,
                ticker TEXT NOT NULL,
                futu_code TEXT,
                sector TEXT,
                scoring_model TEXT,
                score REAL,
                price REAL,
                market_cap REAL,
                strategy_name TEXT
            )
        ''')

        try:
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_trade_date ON daily_screener_results(trade_date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_futu_code ON daily_screener_results(futu_code)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_exchange ON daily_screener_results(exchange)')
        except sqlite3.OperationalError as e:
            logging.error(f"索引创建失败: {e}")
            
        conn.commit()
        conn.close()

    def save_signals(self, df: pd.DataFrame, strategy_name: str) -> bool:
        if df.empty:
            logging.warning("交易信号池为空，跳过数据库写入。")
            return False

        trade_date = datetime.now().date().isoformat()
        records = []
        for _, row in df.iterrows():
            records.append((
                trade_date,
                row.get('Exchange', 'Unknown'),
                row.get('Ticker'),
                row.get('Futu_Code', ''),
                row.get('Target_Sector'),
                row.get('Scoring_Model'),
                float(row.get('Score', 0.0)),
                float(row.get('Price', 0.0)),
                float(row.get('Market Cap_Value', 0.0)),
                strategy_name
            ))

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.executemany('''
                INSERT INTO daily_screener_results (trade_date, exchange, ticker, futu_code, sector, scoring_model, score, price, market_cap, strategy_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', records)
            conn.commit()
            logging.info(f"💾 成功将 {len(records)} 只标的写入交易数据库: {self.db_path.name}")
            return True
        except Exception as e:
            logging.error(f"❌ 数据库写入失败: {e}")
            return False
        finally:
            conn.close()

# ==========================================
# 🔌 数据源工厂：筛选器获取层 (Data Fetcher Layer)
# ==========================================

class DataFetcher(ABC):
    """统一数据获取接口"""
    @abstractmethod
    def fetch(self, filters: dict, max_retries: int = 3) -> pd.DataFrame:
        pass

class FinvizDataFetcher(DataFetcher):
    """美股 Finviz API 数据源适配器"""
    def fetch(self, filters: dict, max_retries: int = 3) -> pd.DataFrame:
        finviz_supported_exchanges = ['ANY', 'AMEX', 'NASDAQ', 'NYSE']
        target_exchange = filters.get('Exchange', 'ANY').upper()
        
        if target_exchange not in finviz_supported_exchanges:
            logging.error(f"🔌 Finviz 适配器拦截: 暂不支持 [{target_exchange}] 市场。")
            return pd.DataFrame()

        for attempt in range(max_retries):
            try:
                screener = Financial() 
                screener.set_filter(filters_dict=filters)
                df = screener.screener_view()
                return df if df is not None else pd.DataFrame()
            except Exception as e:
                logging.warning(f"Finviz API 请求异常 (尝试 {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    sleep_time = 3 * (2 ** attempt)
                    logging.info(f"⏳ 休眠 {sleep_time} 秒后重试...")
                    time.sleep(sleep_time)
                else:
                    logging.error(f"❌ Finviz API 最终请求失败: {e}")
                    return pd.DataFrame()
        return pd.DataFrame()

class FutuDataFetcher(DataFetcher):
    """港股 富途 OpenAPI 数据源适配器"""
    def fetch(self, filters: dict, max_retries: int = 3) -> pd.DataFrame:
        try:
            from futu import OpenQuoteContext, Market, SimpleFilter, FinancialFilter, StockField, RET_OK
        except ImportError:
            logging.error("❌ 缺少富途运行库！请执行 `pip install futu-api` 安装依赖。")
            return pd.DataFrame()

        logging.info("🔌 路由至 Futu OpenAPI: 正在连接本地网关筛选港股标的...")
        
        try:
            quote_ctx = OpenQuoteContext(host='127.0.0.1', port=11111)
        except Exception as e:
            logging.error(f"❌ 无法连接富途网关: {e}")
            return pd.DataFrame()

        # 🚨 修正错误：准确组装 Filter 对象，向其 stock_field 属性赋值
        filter_list = []
        
        simple_filter = SimpleFilter()
        simple_filter.stock_field = StockField.CUR_PRICE  # 指定针对哪个字段进行过滤
        simple_filter.filter_min = 1.0  # type: ignore # 基础防身：价格 > 1 HKD 过滤仙股
        filter_list.append(simple_filter)
        
        if filters.get("P/E") == "Profitable (>0)":
            financial_filter = FinancialFilter()
            # 动态适配市盈率特征名
            if hasattr(StockField, 'PE_TTM'): financial_filter.stock_field = StockField.PE_TTM
            elif hasattr(StockField, 'PE_ANNUAL'): financial_filter.stock_field = StockField.PE_ANNUAL
            elif hasattr(StockField, 'PE_RATIO'): financial_filter.stock_field = StockField.PE_RATIO
            
            if financial_filter.stock_field:
                financial_filter.filter_min = 0.01 # type: ignore
                filter_list.append(financial_filter)

        for attempt in range(max_retries):
            try:
                # 第一步 (Discovery)：获取符合条件的股票代码列表
                ret, ls = quote_ctx.get_stock_filter(
                    market=Market.HK, 
                    filter_list=filter_list
                )
                
                if ret == RET_OK:
                    df_filter = ls
                    if df_filter is None or df_filter.empty:
                        quote_ctx.close()
                        return pd.DataFrame()
                        
                    stock_codes = df_filter['stock_code'].tolist()
                    
                    # 第二步 (Enrichment)：调用市场快照接口获取完整的量化特征 (支持最多 400 只批量查询)
                    ret_snap, df_snap = quote_ctx.get_market_snapshot(stock_codes)
                    
                    if ret_snap == RET_OK and not df_snap.empty:
                        # 核心映射字典：将富途快照返回的字段精准投射为系统通用的 Finviz 因子名
                        rename_map = {
                            'code': 'Ticker',
                            'last_price': 'Price',
                            'pe_rate': 'P/E',
                            'pe_ttm': 'P/E',
                            'pb_rate': 'P/B',
                            'total_market_val': 'Market Cap_Value'
                        }
                        df_snap.rename(columns={k: v for k, v in rename_map.items() if k in df_snap.columns}, inplace=True)
                        
                        # 处理富途返回的绝对值市值，统一转换为 Billion (十亿) 量级
                        if 'Market Cap_Value' in df_snap.columns:
                            df_snap['Market Cap_Value'] = df_snap['Market Cap_Value'] / 1e9
                            
                        # 填补缺失的特征以保证底层 Z-score 打分不抛错
                        required_cols = ['PEG', 'ROE', 'Oper M', 'Gross M', 'EPS next 5Y', 'P/FCF', 'Sales past 5Y']
                        for col in required_cols:
                            if col not in df_snap.columns:
                                df_snap[col] = np.nan
                                
                        quote_ctx.close()
                        return df_snap
                    else:
                        logging.warning(f"获取富途市场快照失败或无返回: {df_snap}")
                else:
                    logging.warning(f"富途 API 筛选异常码返回: {ls}")
            except Exception as e:
                logging.warning(f"富途 API 请求异常 (尝试 {attempt + 1}/{max_retries}): {e}")
            
            time.sleep(3 * (2 ** attempt))

        quote_ctx.close()
        return pd.DataFrame()

# ==========================================
# 🏗️ 架构契约：券商拦截器
# ==========================================

class FutuBrokerFilter:
    @staticmethod
    def apply(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty: return df
        df_futu = df.copy()

        invalid_suffixes = r'(-W|-U|-P)$'
        original_len = len(df_futu)
        df_futu = df_futu[~df_futu['Ticker'].str.contains(invalid_suffixes, regex=True, na=False)]
        
        if len(df_futu) < original_len:
            logging.info(f"🛡️ 富途规则拦截: 剔除 {original_len - len(df_futu)} 只衍生品/优先股标的")

        df_futu['Clean_Ticker'] = df_futu['Ticker'].str.replace('-', '.', regex=False)

        def map_futu_market(exchange_name):
            ex_upper = str(exchange_name).upper()
            if ex_upper in ['NASDAQ', 'NYSE', 'AMEX', 'US']:
                return 'US.'
            elif ex_upper in ['HK', 'HKEX']:
                return 'HK.'
            return 'US.' 

        df_futu['Futu_Prefix'] = df_futu['Exchange'].apply(map_futu_market)
        df_futu['Futu_Code'] = df_futu['Futu_Prefix'] + df_futu['Clean_Ticker']
        
        df_futu.drop(columns=['Clean_Ticker', 'Futu_Prefix'], inplace=True)
        return df_futu

# ==========================================
# 🏗️ 架构契约：打分策略抽象
# ==========================================

class ScoringStrategy(ABC):
    @abstractmethod
    def score(self, df: pd.DataFrame) -> pd.DataFrame:
        pass

    def _z_score(self, series: pd.Series) -> pd.Series:
        if series.empty or series.std() == 0 or pd.isna(series.std()):
            return pd.Series(np.zeros(len(series)), index=series.index)
        
        lower_bound = series.quantile(0.01)
        upper_bound = series.quantile(0.99)
        clipped_series = series.clip(lower=lower_bound, upper=upper_bound)
        
        return (clipped_series - clipped_series.mean()) / clipped_series.std()

class TechnologySectorStrategy(ScoringStrategy):
    def score(self, df: pd.DataFrame) -> pd.DataFrame:
        df_scored = df.copy()
        peg_z = -self._z_score(df_scored['PEG']) if 'PEG' in df_scored.columns else 0
        roe_z = self._z_score(df_scored['ROE']) if 'ROE' in df_scored.columns else 0
        margin_z = self._z_score(df_scored['Oper M']) if 'Oper M' in df_scored.columns else 0
        eps_z = self._z_score(df_scored['EPS next 5Y']) if 'EPS next 5Y' in df_scored.columns else 0
        cap_z = self._z_score(df_scored['Market Cap_Value']) if 'Market Cap_Value' in df_scored.columns else 0

        df_scored['Score'] = 0.20 * peg_z + 0.15 * roe_z + 0.15 * margin_z + 0.30 * eps_z + 0.20 * cap_z
        df_scored['Scoring_Model'] = 'Tech Quality-Growth-Size'
        return df_scored

class CyclicalGrowthStrategy(ScoringStrategy):
    def score(self, df: pd.DataFrame) -> pd.DataFrame:
        df_scored = df.copy()
        pfcf_z = -self._z_score(df_scored['P/FCF']) if 'P/FCF' in df_scored.columns else 0
        sales_z = self._z_score(df_scored['Sales past 5Y']) if 'Sales past 5Y' in df_scored.columns else 0
        gross_m_z = self._z_score(df_scored['Gross M']) if 'Gross M' in df_scored.columns else 0
        cap_z = self._z_score(df_scored['Market Cap_Value']) if 'Market Cap_Value' in df_scored.columns else 0

        df_scored['Score'] = 0.20 * pfcf_z + 0.30 * sales_z + 0.20 * gross_m_z + 0.30 * cap_z
        df_scored['Scoring_Model'] = 'Cyclical Size-Sales'
        return df_scored

class DefaultScoring(ScoringStrategy):
    def score(self, df: pd.DataFrame) -> pd.DataFrame:
        df_scored = df.copy()
        df_scored['Score'] = 0.0
        df_scored['Scoring_Model'] = 'Default'
        return df_scored

# ==========================================
# 🏭 调度层：多板块截面筛选引擎
# ==========================================

class MultiSectorPipelineEngine:
    def __init__(self, config_path: str, target_market: str = 'NASDAQ'):
        self.config = self._load_config(config_path)
        self.strategy_name = self.config.get('strategy_name', 'default_strategy')
        self.target_market = target_market.upper()
        
        # 数据源策略路由
        if self.target_market == 'HK':
            self.fetcher = FutuDataFetcher()
        else:
            self.fetcher = FinvizDataFetcher()
        
        self.scoring_registry = {
            'technology_strategy': TechnologySectorStrategy(),
            'cyclical_growth_strategy': CyclicalGrowthStrategy(),
            'default': DefaultScoring()
        }
        
    def _load_config(self, path: str) -> dict:
        if not Path(path).exists():
            raise FileNotFoundError(f"配置文件缺失: {path}")
        with open(path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)

    def _clean_data(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty: return df
        df_clean = df.copy()
        
        exclude_industries = [
            'Information Technology Services',
            'Electronics & Computer Distribution',
            'Staffing & Employment Services'
        ]
        if 'Industry' in df_clean.columns:
            df_clean = df_clean[~df_clean['Industry'].isin(exclude_industries)]

        df_clean.replace('-', np.nan, inplace=True)
        
        if 'Market Cap' in df_clean.columns and 'Market Cap_Value' not in df_clean.columns:
            def parse_market_cap(val):
                if pd.isna(val) or val == '-': return np.nan
                val_str = str(val).replace(',', '')
                try:
                    if val_str.endswith('T'): return float(val_str[:-1]) * 1000
                    elif val_str.endswith('B'): return float(val_str[:-1])
                    elif val_str.endswith('M'): return float(val_str[:-1]) / 1000
                    else: return float(val_str)
                except ValueError:
                    return np.nan
            df_clean['Market Cap_Value'] = df_clean['Market Cap'].apply(parse_market_cap)

        cols_to_clean = [
            'P/E', 'PEG', 'P/S', 'P/B', 'Price', 'Change', 'Volume', 
            'ROE', 'Oper M', 'Gross M', 'EPS next 5Y', 'P/FCF', 'Sales past 5Y'
        ]
        
        for col in cols_to_clean:
            if col in df_clean.columns:
                df_clean[col] = df_clean[col].astype(str).str.replace('%', '', regex=False)
                df_clean[col] = df_clean[col].str.replace(',', '', regex=False)
                df_clean[col] = pd.to_numeric(df_clean[col], errors='coerce')
                
        df_clean.fillna(df_clean.mean(numeric_only=True), inplace=True)
        return df_clean

    def run_pipeline(self, min_score_threshold: float = 0.2) -> pd.DataFrame:
        logging.info(f"🚀 启动 [{self.target_market}] 市场随机轮换引擎: {self.strategy_name} | 质量阈值: {min_score_threshold}")
        
        sectors_config = self.config.get('sectors', {})
        all_sector_data = []

        for sector_name, settings in sectors_config.items():
            filters = settings.get('filters', {})
            filters['Exchange'] = self.target_market
            
            strategy_key = settings.get('scoring_strategy', 'default')
            
            logging.info(f"⏳ 处理板块 [{sector_name}] | 策略 [{strategy_key}] | 市场 [{self.target_market}]")
            time.sleep(2)
            
            # 使用工厂绑定的 Fetcher 获取数据
            df_raw = self.fetcher.fetch(filters)
            if df_raw.empty:
                logging.warning(f"板块 [{sector_name}] 未抓取到 {self.target_market} 市场数据。")
                continue
                
            df_clean = self._clean_data(df_raw)
            scorer = self.scoring_registry.get(strategy_key, DefaultScoring())
            df_scored = scorer.score(df_clean)
            
            df_scored['Target_Sector'] = sector_name
            df_scored['Exchange'] = self.target_market
            
            df_futu_ready = FutuBrokerFilter.apply(df_scored)
            all_sector_data.append(df_futu_ready)

        if not all_sector_data:
            return pd.DataFrame()

        final_universe = pd.concat(all_sector_data, ignore_index=True)
        qualified_universe = final_universe[final_universe['Score'] >= min_score_threshold]
        
        if qualified_universe.empty:
            logging.warning("🚨 当前全市场无股票满足质量底线！")
            return pd.DataFrame()

        trade_pool = qualified_universe.groupby('Target_Sector').sample(n=1, random_state=None).reset_index(drop=True)
        trade_pool = trade_pool.sort_values(by='Target_Sector', ascending=True)
        
        logging.info(f"🎯 最终锁定今日交易池，共 {len(trade_pool)} 只标的")
        return trade_pool

# ==========================================
# 🚀 主程序入口
# ==========================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="多市场量化板块轮动选股引擎")
    parser.add_argument(
        '--market', 
        type=str, 
        choices=['NASDAQ', 'HK', 'NYSE'], 
        default='NASDAQ', 
        help='指定目标交易所 (如 NASDAQ, HK)'
    )
    parser.add_argument(
        '--config', 
        type=str, 
        default='strategy_pipeline.yaml', 
        help='指定 YAML 策略配置文件路径'
    )
    args = parser.parse_args()

    engine = MultiSectorPipelineEngine(config_path=args.config, target_market=args.market)
    
    # 港股因为底层财务指标缺失，容易拿0分，可以适当降低阈值供测试
    threshold = 0.0 if args.market == 'HK' else 0.2
    portfolio = engine.run_pipeline(min_score_threshold=threshold) 
    
    if not portfolio.empty:
        display_cols = ['Ticker', 'Futu_Code', 'Target_Sector', 'Scoring_Model', 'Score', 'Price']
        available_cols = [c for c in display_cols if c in portfolio.columns]
        print(f"\n🏆 今日 [{args.market}] 大盘随机轮替交易池 (已适配富途API):")
        print(portfolio[available_cols].to_string(index=False))
        
        db_path = DB_DIR / "quant_system.db"
        repository = SQLiteTradeRepository(db_path)
        repository.save_signals(df=portfolio, strategy_name=engine.strategy_name)