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
        cursor.execute("ALTER TABLE market_news ADD COLUMN translated_title TEXT")
        cursor.execute("ALTER TABLE market_news ADD COLUMN translated_content TEXT")
        
        # 将旧数据的 translated 字段用原文安全填充
        cursor.execute("UPDATE market_news SET translated_title = title WHERE translated_title IS NULL")
        cursor.execute("UPDATE market_news SET translated_content = content WHERE translated_content IS NULL")
        
        conn.commit()
        print("✅ 数据库升级完成！market_news 表已成功挂载双轨翻译字段！")
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e).lower():
            print("⚡ 翻译字段已存在，无需重复升级。")
        else:
            print(f"❌ 升级失败: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    upgrade_database()