import sqlite3, os
db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
conn = sqlite3.connect(db_path)
try:
    conn.execute("ALTER TABLE ai_decision_memory ADD COLUMN translated_reasoning TEXT")
    conn.commit()
    print("✅ ai_decision_memory 增加 translated_reasoning 字段成功！")
except Exception as e:
    print(f"⚡ 升级跳过: {e}")
conn.close()