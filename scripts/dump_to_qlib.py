#!/usr/bin/env python3
import argparse
import logging
import sys
import os
import yfinance as yf
import pandas as pd
from pathlib import Path

# 设置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("QlibDumper")

# 假设这是我们需要追踪的标的池（进攻端池）
WATCH_LIST = ["NVDA", "AAPL", "TSLA", "MSFT", "AMD", "META", "GOOGL", "AMZN"]

def fetch_raw_data(symbols: list, start_date: str, end_date: str, csv_dir: str):
    """
    从 Yahoo Finance 抓取日线数据并保存为 Qlib 兼容的 CSV 格式
    """
    logger.info(f"Fetching raw data for {len(symbols)} symbols from {start_date} to {end_date}...")
    os.makedirs(csv_dir, exist_ok=True)
    
    for sym in symbols:
        try:
            df = yf.download(sym, start=start_date, end=end_date, progress=False)
            if df is None or df.empty:
                logger.warning(f"No data found for {sym}")
                continue
                
            # 消除 YFinance 可能产生的 MultiIndex 列
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
                
            df.reset_index(inplace=True)
            # Qlib 要求的数据列标准命名
            df.rename(columns={
                'Date': 'date', 'Open': 'open', 'High': 'high', 
                'Low': 'low', 'Close': 'close', 'Volume': 'volume', 
                'Adj Close': 'adjclose'
            }, inplace=True)
            
            # 字段名全部转小写
            df.columns = [str(c).lower() for c in df.columns]
            
            # 保存为 CSV
            csv_path = os.path.join(csv_dir, f"{sym}.csv")
            df.to_csv(csv_path, index=False)
            logger.debug(f"Saved {sym} to {csv_path}")
        except Exception as e:
            logger.error(f"Failed to fetch {sym}: {e}")

def convert_and_dump_to_bin(source_dir: str, target_dir: str):
    """
    调用 Qlib 的内部工具 DumpDataAll 将 CSV 转化为高速查询的 bin 格式
    """
    logger.info(f"Dumping data from {source_dir} to Qlib format at {target_dir}...")
    from qlib.data.dump import DumpDataAll
    # 初始化 Dumper: 设定日线级别，日期列名为 date
    dumper = DumpDataAll(csv_path=source_dir, qlib_dir=target_dir, freq="day", max_workers=4)
    dumper.dump()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Qlib Data Pipeline Adapter")
    parser.add_argument("--start", type=str, required=True, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, required=True, help="End date (YYYY-MM-DD)")
    parser.add_argument("--csv_dir", type=str, default="./data/raw_csv", help="Temp CSV Path")
    parser.add_argument("--target_dir", type=str, default="./data/qlib_bin", help="Qlib Data Path")
    
    args = parser.parse_args()
    
    try:
        logger.info("--- Starting Daily Qlib Data Sync ---")
        
        # 1. 抓取并清洗为 CSV
        fetch_raw_data(WATCH_LIST, args.start, args.end, args.csv_dir)
        
        # 2. 将 CSV 目录转换为 Qlib 二进制库
        convert_and_dump_to_bin(args.csv_dir, args.target_dir)
        
        logger.info("--- Sync Completed Successfully ---")
    except Exception as e:
        logger.error(f"Failed to dump data to Qlib: {e}")
        sys.exit(1)