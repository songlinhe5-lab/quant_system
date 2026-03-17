import sqlite3, os
db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
conn = sqlite3.connect(db_path)
try:
    conn.execute("ALTER TABLE system_telemetry ADD COLUMN disk_usage REAL DEFAULT 0;")
    conn.execute("ALTER TABLE system_telemetry ADD COLUMN active_tasks INTEGER DEFAULT 0;")
    conn.execute("ALTER TABLE system_telemetry ADD COLUMN uptime_sec REAL DEFAULT 0;")
    conn.commit()
    print("✅ system_telemetry 表结构升级成功！")
except Exception as e:
    print(f"⚡ 升级跳过: {e}")
conn.close()