import sqlite3
from dateutil import parser
from datetime import timezone

def clean_database():
    print("🧹 开始清洗数据库时间戳格式...")
    conn = sqlite3.connect("../data/quant_system.db")
    cursor = conn.cursor()

    # 1. 清洗 account_history 表
    cursor.execute("SELECT id, timestamp FROM account_history")
    rows = cursor.fetchall()
    updated_acc = 0
    
    for row_id, ts in rows:
        if isinstance(ts, str):
            try:
                # 将字符串解析为北京/本地时间，并转为绝对的 float 时间戳
                dt = parser.parse(ts)
                if dt.tzinfo is None:
                    # 如果原字符串没有时区，假设它产生于本地环境
                    dt = dt.replace(tzinfo=timezone.utc) # 根据你的实际生成地可调
                float_ts = dt.timestamp()
                cursor.execute("UPDATE account_history SET timestamp = ? WHERE id = ?", (float_ts, row_id))
                updated_acc += 1
            except Exception as e:
                print(f"⚠️ 解析失败跳过: ID={row_id}, TS={ts}, Error={e}")

    # 2. 清洗 trade_ledger 表
    cursor.execute("SELECT order_id, timestamp FROM trade_ledger")
    trade_rows = cursor.fetchall()
    updated_trade = 0
    
    for order_id, ts in trade_rows:
        if isinstance(ts, str):
            try:
                dt = parser.parse(ts)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                float_ts = dt.timestamp()
                cursor.execute("UPDATE trade_ledger SET timestamp = ? WHERE order_id = ?", (float_ts, order_id))
                updated_trade += 1
            except Exception:
                pass

    conn.commit()
    conn.close()
    print(f"✅ 清洗完成！转换了 {updated_acc} 条快照记录，{updated_trade} 条交易记录。")

if __name__ == "__main__":
    clean_database()