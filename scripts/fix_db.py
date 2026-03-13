import sqlite3
import os

def fix_database():
    db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
    
    if not os.path.exists(db_path):
        print(f"❌ 找不到数据库文件: {db_path}")
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS market_news (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT,
                source TEXT,
                published_ts REAL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(symbol, title)
            )
        """)
        conn.commit()
        print("✅ 数据库热修复完成！market_news (市场新闻表) 已成功挂载！")
    except Exception as e:
        print(f"❌ 修复失败: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    fix_database()