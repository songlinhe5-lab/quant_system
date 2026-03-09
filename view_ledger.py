import sqlite3
import pandas as pd
from datetime import datetime

def view_trading_ledger():
    print("📊 正在拉取底层物理交易账本...\n" + "="*50)
    conn = sqlite3.connect("data/quant_system.db")
    
    query = """
    SELECT 
        datetime(timestamp, 'unixepoch', 'localtime') as Trade_Time,
        symbol as Symbol,
        action as Action,
        qty as Quantity,
        price as Price,
        commission as Fee,
        (qty * price) as Turnover
    FROM trade_ledger 
    ORDER BY timestamp DESC
    """
    
    try:
        df = pd.read_sql_query(query, conn)
        if df.empty:
            print("📭 当前账本为空，尚未产生任何交易记录。")
        else:
            # 格式化金额显示
            df['Price'] = df['Price'].apply(lambda x: f"${x:.2f}")
            df['Fee'] = df['Fee'].apply(lambda x: f"${x:.2f}")
            df['Turnover'] = df['Turnover'].apply(lambda x: f"${x:,.2f}")
            print(df.to_string(index=False))
            print("\n💰 累计摩擦成本 (Total Fees): ${:.2f}".format(
                pd.read_sql_query("SELECT SUM(commission) as tf FROM trade_ledger", conn)['tf'].iloc[0]
            ))
    except Exception as e:
        print(f"❌ 读取账本失败: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    view_trading_ledger()