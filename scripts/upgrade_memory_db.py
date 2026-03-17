import sqlite3
import os

def upgrade_database():
    db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
    if not os.path.exists(db_path):
        print(f"❌ 找不到数据库文件: {db_path}")
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_token_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                source_plugin TEXT NOT NULL,
                model_name TEXT NOT NULL,
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                total_tokens INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        print("✅ 数据库升级完成！[ai_token_ledger] 物理审计账单表已成功挂载！")
    except Exception as e:
        print(f"❌ 升级失败: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    upgrade_database()