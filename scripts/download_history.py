# scripts/download_history.py
import os
import yfinance as yf
import pandas as pd

def download_real_data(symbol="AAPL", interval="5m", period="5d"):
    print(f"📥 正在跨洋连接 Yahoo Finance，下载 [{symbol}] 的真实历史数据...")
    
    # 1. 调用 yfinance 接口拉取数据
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=period, interval=interval)

    if df.empty:
        print("❌ 下载失败：未获取到任何数据，请检查网络或股票代码！")
        return

    # 2. 清洗数据格式 (对齐我们的 CSVProvider 标准)
    df.reset_index(inplace=True)
    
    # 雅虎返回的时间列可能叫 Datetime 或 Date
    time_col = 'Datetime' if 'Datetime' in df.columns else 'Date'
    
    df = df.rename(columns={
        time_col: 'timestamp',
        'Open': 'open',
        'High': 'high',
        'Low': 'low',
        'Close': 'close',
        'Volume': 'volume'
    })

    # 3. 将美国时间戳格式化为干净的字符串: YYYY-MM-DD HH:MM:SS
    # 丢弃时区信息，让我们的时光机跑得更纯粹
    df['timestamp'] = df['timestamp'].dt.tz_localize(None).dt.strftime('%Y-%m-%d %H:%M:%S')

    # 4. 只保留核心列
    df = df[['timestamp', 'open', 'high', 'low', 'close', 'volume']]

    # 5. 确保 data 目录存在并保存文件
    os.makedirs("data", exist_ok=True)
    file_path = f"data/{symbol}_real_history.csv"
    
    df.to_csv(file_path, index=False)
    
    print(f"✅ 下载并清洗完成！共捕获 {len(df)} 条 [{interval}] 级别的 K 线数据。")
    print(f"📁 真实战场数据已装载至: {file_path}")

if __name__ == "__main__":
    # 我们先拿苹果过去 5 天，每 5 分钟一根的 K 线练手
    download_real_data("AAPL", interval="5m", period="5d")