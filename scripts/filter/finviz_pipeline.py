import logging
import pandas as pd
from pathlib import Path
from abc import ABC, abstractmethod
from finvizfinance.screener.overview import Overview
import yaml

# 配置日志
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
LOG_FILE = PROJECT_ROOT / "logs" / "screener.log"
LOG_FILE.parent.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - [%(name)s] %(message)s',
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()]
)

# ==========================================
# 🏗️ 架构契约：数据管道抽象接口 (Strategy Interface)
# ==========================================
class BasePipelineEngine(ABC):
    """
    数据提取与清洗管道基类 (Strategy)
    要求所有子类必须输出纯数值型、无脏数据的标准化 DataFrame
    """
    def __init__(self, config_path: str):
        self.config_path = config_path

    @abstractmethod
    def run_pipeline(self, target_layer: str = 'daily') -> pd.DataFrame:
        pass

class FinvizPipelineEngine(BasePipelineEngine):
    """
    量化筛选漏斗引擎：支持多周期（月、周、日）级联筛选
    """
    def __init__(self, config_path: str):
        self.config_path = config_path
        self.config = self._load_config(config_path)
        self.strategy_name = self.config.get('strategy_name', 'default_strategy')
        # 实例化 Finviz API
        self.screener = Overview()
        
    def _load_config(self, path: str) -> dict:
        if not Path(path).exists():
            raise FileNotFoundError(f"配置文件缺失: {path}")
        with open(path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)

    def _fetch_layer(self, layer_name: str) -> pd.DataFrame:
        """调用 finvizfinance 获取单层维度的股票数据"""
        layer_config = self.config.get(layer_name, {})
        if not layer_config:
            logging.warning(f"缺少 {layer_name} 配置，跳过此层筛选。")
            return pd.DataFrame()

        signal = layer_config.get('signal', '')
        filters = layer_config.get('filters', {})
        
        logging.info(f"正在执行 [{layer_name}] 层级抓取... 过滤条件: {filters}")
        try:
            self.screener.set_filter(signal=signal, filters_dict=filters)
            df = self.screener.screener_view()
            if df is None or df.empty:
                return pd.DataFrame()
            return df
        except Exception as e:
            logging.error(f"Finviz API 请求失败 [{layer_name}]: {e}")
            return pd.DataFrame()

    def run_pipeline(self, target_layer: str = 'daily') -> pd.DataFrame:
        """
        执行级联漏斗筛选
        :param target_layer: 'monthly', 'weekly', 'daily'
        """
        logging.info(f"🚀 启动策略: {self.strategy_name} | 目标维度: {target_layer}")
        
        # 1. 强制执行月度初筛 (Base Universe)
        df_monthly = self._fetch_layer('monthly')
        if df_monthly.empty:
            logging.warning("月度股票池为空，流水线终止。")
            return pd.DataFrame()
            
        if target_layer == 'monthly':
            return df_monthly

        # 2. 执行周度筛选并取交集 (Pandas 矢量化交集)
        df_weekly_raw = self._fetch_layer('weekly')
        if df_weekly_raw.empty:
            return pd.DataFrame()
            
        # 性能规范：利用 isin 进行矢量化求交集
        df_weekly = df_weekly_raw[df_weekly_raw['Ticker'].isin(df_monthly['Ticker'])]
        logging.info(f"周度过滤后剩余标的数: {len(df_weekly)}")
        
        if target_layer == 'weekly':
            return df_weekly

        # 3. 执行日度筛选并取交集
        df_daily_raw = self._fetch_layer('daily')
        if df_daily_raw.empty:
            return pd.DataFrame()
            
        df_daily = df_daily_raw[df_daily_raw['Ticker'].isin(df_weekly['Ticker'])]
        logging.info(f"日度最终精筛标的数: {len(df_daily)}")
        
        return df_daily

# ==========================================
# 模块调用演示 (可在 main.py 或 Jupyter 中运行)
# ==========================================
if __name__ == "__main__":
    # 初始化引擎
    engine = FinvizPipelineEngine('strategy_pipeline.yaml')
    
    # 模拟周五盘后运行：获取周度 Watchlist
    # weekly_watchlist = engine.run_pipeline(target_layer='weekly')
    # print("周度观察池:\n", weekly_watchlist[['Ticker', 'Company', 'Price']])
    
    # 模拟每日盘前运行：获取日内操作信号
    daily_action_list = engine.run_pipeline(target_layer='daily')
    print("\n🚨 今日操作信号 (Top Picks):\n", daily_action_list[['Ticker', 'Price', 'Change', 'Relative Volume']])