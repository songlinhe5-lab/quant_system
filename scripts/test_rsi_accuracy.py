import yfinance as yf
import pandas as pd
import pandas_ta as ta
import time
from typing import cast, Any

def fetch_and_calculate_rsi(symbol: str, interval: str, period: str, description: str):
    """
    拉取指定跨度的数据，并计算 RSI 14
    """
    print(f"\n{'='*50}")
    print(f"🧪 测试组: {description}")
    print(f"🎯 标的: {symbol} | 周期: {interval} | 拉取跨度: {period}")
    print(f"{'='*50}")
    
    try:
        # 1. 使用 yf.Ticker 拉取数据，强制包含盘前盘后 (prepost=True) 防止跳空断层
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval, prepost=True)
        
        if df is None or df.empty:
            print("❌ 拉取数据失败或数据为空。")
            return
            
        # 2. 清洗空值 (处理盘外无交易时段的 NaN)
        df = df.ffill().dropna()
        kline_count = len(df)
        print(f"📦 实际获取到有效 K 线数量: {kline_count} 根")
        
        if kline_count < 15:
            print("❌ K线数量连 15 根都不到，连 RSI 的基础窗口都不够，无法计算！")
            return
            
        # 3. 核心计算：使用 pandas_ta 计算 RSI (底层自动使用 Wilder's SMMA/RMA)
        # 🌟 添加 type: ignore 消除 Pylance 由于 pandas_ta 缺少类型存根导致的误报红线
        df['RSI_14'] = ta.rsi(df['Close'], length=14)  # type: ignore
        
        # 4. 打印最后 5 根 K 线的计算结果
        print("\n📊 最后 5 根 K 线的计算结果：")
        # 格式化时间显示 (🌟 显式转换为 DatetimeIndex 消除 Pylance 警告)
        df.index = pd.DatetimeIndex(df.index).tz_convert('Asia/Shanghai') 
        
        # 截取最后 5 行，展示 Close 和 RSI_14
        tail_df = df[['Close', 'RSI_14']].tail(5)
        
        for idx, row in tail_df.iterrows():
            close_val = row['Close']
            rsi_val = row['RSI_14']
            rsi_str = f"{rsi_val:.2f}" if pd.notna(rsi_val) else "NaN"
            
            # 🌟 显式包装为 pd.Timestamp，并通过 cast(Any, idx) 消除 Pylance 针对 Hashable 类型的传参警告
            time_str = pd.Timestamp(cast(Any, idx)).strftime('%Y-%m-%d %H:%M:%S')
            
            print(f"[{time_str}] 收盘价: {close_val:8.2f} | RSI_14: {rsi_str}")
            
        print(f"\n💡 【最终核对】请打开您的看盘软件，查看 {symbol} 在 {interval} 级别下，最新的一根 RSI 14 是否为: {tail_df['RSI_14'].iloc[-1]:.2f}")
        
    except Exception as e:
        print(f"💥 测试异常: {e}")

if __name__ == "__main__":
    # 设定我们要测试的标的，例如特斯拉
    TEST_SYMBOL = "TSLA"
    
    # ==========================================
    # 🕒 场景 1：1 分钟级别 (极速高频) 测试
    # ==========================================
    print("\n\n" + "🚀" * 3 + " 开始 1 分钟级别 (1m) 测试 " + "🚀" * 3)
    
    # 🔴 错误做法：只拉取最近 1 小时的数据 (约 60 根，远达不到 250 根的工业底线)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="1m", 
        period="1h", 
        description="【严重失真】样本极度不足，早期预热权重污染严重"
    )
    
    time.sleep(2) 
    
    # 🟢 正确做法：拉取 7 天数据 (yfinance 限制 1m 最多只能拉 7d，约 2700 根 K 线，完美收敛)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="1m", 
        period="7d", 
        description="【工业级精准】7天跨度为 1m 级别 API 极限，样本量绝对充足"
    )
    
    time.sleep(2)
    
    # ==========================================
    # 🕒 场景 2：5 分钟级别 (高频波段) 测试
    # ==========================================
    print("\n\n" + "🚀" * 3 + " 开始 5 分钟级别 (5m) 测试 " + "🚀" * 3)
    
    # 🔴 错误做法：只拉取最近 1 天的数据 (大概不到 100 根 K 线)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="5m", 
        period="1d", 
        description="【严重失真】样本不足，预热不充分"
    )
    
    time.sleep(2) 
    
    # 🟢 正确做法：拉取最近 60 天的数据 (yfinance 限制 5m 最多只能拉 60d，上万根 K 线，绝对收敛)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="5m", 
        period="60d", 
        description="【工业级精准】60天跨度为 5m 级别 API 极限，海量样本完美收敛"
    )
    
    time.sleep(2)

    # ==========================================
    # 🕒 场景 3：1 小时级别 (中线波段) 测试
    # ==========================================
    print("\n\n" + "🚀" * 3 + " 开始 1 小时级别 (1h) 测试 " + "🚀" * 3)
    
    # 🔴 错误做法：只拉取 1 个月数据 (实盘每天约 7-16 根，1 个月大概仅 150 根，未达 250 根底线)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="1h", 
        period="1mo", 
        description="【容易被坑】看似 1 个月很长，但 K 线总数不够，导致收敛瑕疵"
    )
    
    time.sleep(2) 
    
    # 🟢 正确做法：拉取 730 天数据 (yfinance 限制 1h 最多只能拉 730d，样本量充沛)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="1h", 
        period="730d", 
        description="【工业级精准】730天为 1h 级别 API 极限，抹平一切算法误差"
    )
    
    time.sleep(2)
    
    # ==========================================
    # 📅 场景 4：日线级别 (长线) 测试
    # ==========================================
    print("\n\n" + "🚀" * 3 + " 开始 日线级别 (1d) 测试 " + "🚀" * 3)
    
    # 🔴 错误做法：只拉取最近 1 个月的数据 (大约 20 多根 K 线)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="1d", 
        period="1mo", 
        description="【严重失真】样本刚过及格线，早期权重污染严重"
    )
    
    time.sleep(2)
    
    # 🟢 正确做法：拉取最近 2 年的数据 (约 500 根 K 线，已远超 250 根工业底线)
    fetch_and_calculate_rsi(
        symbol=TEST_SYMBOL, 
        interval="1d", 
        period="2y", 
        description="【工业级精准】跨年样本 (约500根)，完美收敛"
    )
    
    time.sleep(2)

    # ==========================================
    # 📊 场景 5：日线级别 (跨资产/指数) 极端对比测试
    # ==========================================
    print("\n\n" + "🚀" * 3 + " 开始 日线级别 (1d) 跨资产大盘对比测试 " + "🚀" * 3)
    
    # 设定另一个测试标的，例如标普500 ETF
    ALT_SYMBOL = "SPY"
    
    # 🔴 错误做法：拉取 100 天的数据 (实盘中刨除周末约 70 根 K 线，仍不达 250 根安全底线)
    fetch_and_calculate_rsi(
        symbol=ALT_SYMBOL, 
        interval="1d", 
        period="100d", 
        description="【常犯陷阱】100天跨度看似很长，但去除休市后样本远未达到 250 根安全线"
    )
    
    time.sleep(2)
    
    # 🟢 正确做法：拉取 5 年的数据 (约 1250 根 K 线)
    fetch_and_calculate_rsi(
        symbol=ALT_SYMBOL, 
        interval="1d", 
        period="5y", 
        description="【工业级精准】5 年超长跨度，彻底消化 Wilder's 平滑算法的初始截断误差"
    )