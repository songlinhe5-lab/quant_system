import sqlite3
import os
from pathlib import Path

def clean_latency_data():
    print("🧹 正在启动 [遥测脏数据清理引擎]...")
    
    # 自动寻址：支持在根目录或 scripts 目录下运行
    project_root = Path(__file__).resolve().parent.parent
    db_path = os.path.join(project_root, "data", "quant_system.db")
    
    if not os.path.exists(db_path):
        # Fallback 兼容直接在根目录运行的情况
        db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
        if not os.path.exists(db_path):
            print(f"❌ 找不到数据库文件: {db_path}")
            return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        # 在我们的系统中，正常的延迟应该在 1.5s 以内。
        # 超过 10s (即图表上的 10,000 ms) 绝对是需要清洗的脏数据。
        threshold_seconds = 10.0 
        
        # 1. 探明异常数据量
        cursor.execute("SELECT COUNT(*) FROM system_telemetry WHERE api_latency > ?", (threshold_seconds,))
        bad_rows = cursor.fetchone()[0]
        
        if bad_rows > 0:
            # 2. 精准修复：不删除整行，只将异常的延迟值抹平为 0.0，
            # 这样可以完美保留同一时刻的 CPU、RAM、队列积压等重要参考数据。
            cursor.execute("UPDATE system_telemetry SET api_latency = 0.0 WHERE api_latency > ?", (threshold_seconds,))
            conn.commit()
            print(f"✅ 成功抹平了 {bad_rows} 条异常的高延迟 (超过 {threshold_seconds}s) 记录！")
            print("💡 脏数据已被修正为 0.0，请刷新 Dashboard 大屏查看恢复正常的波形。")
        else:
            print("✅ 数据库中未发现需要清理的异常高延迟数据。")
            
    except Exception as e:
        conn.rollback()
        print(f"\n❌ 清理失败，触发安全回滚: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    clean_latency_data()