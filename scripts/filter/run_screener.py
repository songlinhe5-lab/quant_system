import argparse
import logging
import os
import pandas as pd
import sys
from pathlib import Path

# 引入您编写的核心引擎
from finviz_pipeline import BasePipelineEngine
from dynamic_screener import QuantScreenerEngine, SQLiteStorageAdapter
from pipeline_factory import MarketPipelineFactory

# 配置绝对路径下的日志，防止 cron 运行找不到相对目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

LOG_FILE = PROJECT_ROOT / "logs" / "screener.log"
LOG_FILE.parent.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - [%(name)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)
def clean_screener_data(df: pd.DataFrame) -> pd.DataFrame:
    """🌟 纯函数：清洗金融格式字符串 (解耦以利于单测)"""
    if df.empty:
        return df
    clean_pool = df.copy()
    for col in ["P/E", "Volume", "Price"]:
        if col in clean_pool.columns:
            # 清洗 M (百万) 和 K (千)，并转换为科学计数法格式以便 pd.to_numeric 解析
            clean_pool[col] = clean_pool[col].astype(str).str.replace('M', 'e6').str.replace('K', 'e3')
            # errors='coerce' 会将无法转换的乱码（如 '-'）转为 NaN
            clean_pool[col] = pd.to_numeric(clean_pool[col], errors='coerce')
    # 填充 NaN 为 0，防止后续计算 Z-Score 时报错
    return clean_pool.fillna(0)

def run_market_screening(
    market: str,
    pipeline: BasePipelineEngine,
    screener: QuantScreenerEngine,
    db_adapter: SQLiteStorageAdapter,
):
    """按市场执行筛选流水线。"""
    market_tag = market.upper()
    logging.info(f"🚀 启动 [{market_tag}] 盘前筛选作业...")
    
    # 1. 级联过滤 (Finviz 只能筛美股)
    daily_pool = pipeline.run_pipeline(target_layer='daily')
    if daily_pool.empty:
        logging.warning(f"🚨 [{market_tag}] 漏斗过滤后无目标，终止落盘。")
        return

    # 2. 数据清洗 (调用独立的纯函数)
    clean_pool = clean_screener_data(daily_pool)

    # 3. 动态打分排行并落盘
    ranked_pool = screener.run(clean_pool)
    if not ranked_pool.empty:
        db_adapter.save_results(ranked_pool)
        logging.info(f"✅ [{market_tag}] 筛选落盘完成，等待交易执行器拉取。")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="量化盘前筛选调度器")
    parser.add_argument("--market", type=str, required=True, choices=MarketPipelineFactory.supported_markets(), help="指定筛选市场 (HK/US)")
    args = parser.parse_args()

    # ================= 生产环境组件装配区 =================
    db_path = os.path.join(PROJECT_ROOT, "data", "quant_system.db")
    # 确保数据库目录存在
    db_dir = Path(db_path).parent
    db_dir.mkdir(parents=True, exist_ok=True)
    print(f"数据库路径: {db_path}")

    db_adapter = SQLiteStorageAdapter(db_path=db_path, table_name="daily_screener_results")
    
    screener_config = {
        "filters": {}, 
        "ranking_weights": {"P/E": -0.5, "Volume": 0.5}
    }
    screener = QuantScreenerEngine(screener_config)
    # ====================================================

    yaml_path = os.path.join(PROJECT_ROOT, "scripts", "filter", "strategy_pipeline.yaml")
    pipeline = MarketPipelineFactory.create(args.market, yaml_path)
    run_market_screening(args.market, pipeline, screener, db_adapter)