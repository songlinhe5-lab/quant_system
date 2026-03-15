import sqlite3
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from pathlib import Path

def generate_performance_report(db_path="data/quant_system.db"):
    if not Path(db_path).exists():
        print(f"🚨 数据库文件 {db_path} 不存在！")
        return

    # 1. 读取历史账本数据
    conn = sqlite3.connect(db_path)
    df = pd.read_sql_query("SELECT timestamp, total_assets, cash, positions_value FROM account_history ORDER BY timestamp ASC", conn)
    conn.close()

    if df.empty or len(df) < 2:
        print("⚠️ 数据点不足，系统刚启动还未积累足够的资产快照。请让系统多运行一会儿。")
        return

    # 2. 数据清洗与时间索引化
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df.set_index('timestamp', inplace=True)

    # 3. 核心指标计算 (PnL & Drawdown)
    initial_capital = df['total_assets'].iloc[0]
    final_capital = df['total_assets'].iloc[-1]
    
    # 累计收益率计算公式：$Total PnL = \frac{Final Capital - Initial Capital}{Initial Capital} \times 100\%$
    total_pnl_pct = (final_capital - initial_capital) / initial_capital * 100

    # 最大回撤计算 (Max Drawdown)
    df['cummax'] = df['total_assets'].cummax()
    df['drawdown'] = (df['total_assets'] - df['cummax']) / df['cummax'] * 100
    max_drawdown = df['drawdown'].min()

    # 4. 可视化绘制
    # 设置图表风格（这里使用 matplotlib 默认风格，你也可以 pip install seaborn 来让图表更现代）
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), gridspec_kw={'height_ratios': [3, 1]})
    fig.suptitle('Quant Empire - Performance Report', fontsize=16, fontweight='bold')

    # 上半部分：资金曲线 (Equity Curve)
    ax1.plot(df.index, df['total_assets'], label='Total Assets', color='#1f77b4', linewidth=2)
    ax1.plot(df.index, df['cash'], label='Cash', color='#2ca02c', linestyle='--', alpha=0.7)
    ax1.fill_between(df.index, df['total_assets'], initial_capital, where=(df['total_assets'] > initial_capital), color='green', alpha=0.1)
    ax1.fill_between(df.index, df['total_assets'], initial_capital, where=(df['total_assets'] < initial_capital), color='red', alpha=0.1)
    
    ax1.set_ylabel('Capital (HKD)', fontsize=12)
    ax1.legend(loc='upper left')
    ax1.grid(True, linestyle=':', alpha=0.6)
    
    # 在图表右上角打印核心数据
    stats_text = f"Initial: ${initial_capital:,.2f}\nFinal: ${final_capital:,.2f}\nPnL: {total_pnl_pct:.2f}%\nMax DD: {max_drawdown:.2f}%"
    ax1.text(0.98, 0.05, stats_text, transform=ax1.transAxes, fontsize=12, verticalalignment='bottom', horizontalalignment='right', bbox=dict(boxstyle='round', facecolor='white', alpha=0.8))

    # 下半部分：水下曲线 (Drawdown Chart)
    ax2.fill_between(df.index, df['drawdown'], 0, color='#d62728', alpha=0.5)
    ax2.plot(df.index, df['drawdown'], color='#d62728', linewidth=1)
    ax2.set_ylabel('Drawdown (%)', fontsize=12)
    ax2.set_xlabel('Time', fontsize=12)
    ax2.grid(True, linestyle=':', alpha=0.6)
    
    # 优化时间轴显示
    ax2.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d %H:%M'))
    plt.xticks(rotation=45)
    
    plt.tight_layout()
    plt.savefig('equity_curve.png', dpi=300)
    print("✅ 资金曲线已生成并保存为 equity_curve.png")
    plt.show()

if __name__ == "__main__":
    generate_performance_report()