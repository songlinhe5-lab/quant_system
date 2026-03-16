import sqlite3
import pandas as pd
import os
from pathlib import Path

def view_all_tables():
    print("🔍 正在启动量化数据库全域透视引擎...")
    
    # 自动寻址
    project_root = Path(__file__).resolve().parent.parent
    db_path = os.path.join(project_root, "data", "quant_system.db")
    
    if not os.path.exists(db_path):
        print(f"❌ 找不到数据库文件: {db_path}")
        print("💡 请确保系统至少启动过一次，或处于正确的项目根目录下。")
        return

    conn = sqlite3.connect(db_path)
    
    try:
        # 获取所有表名
        query = "SELECT name FROM sqlite_master WHERE type='table';"
        tables = pd.read_sql_query(query, conn)['name'].tolist()
        
        # 过滤掉 sqlite 系统自带的内部表
        tables = [t for t in tables if not t.startswith('sqlite_')]
        
        print(f"📂 成功连接核心数据库！共发现 {len(tables)} 张物理表。\n" + "="*60)
        
        for table in tables:
            print(f"\n📊 【数据表】: {table.upper()}")
            
            # 读取总行数
            count_df = pd.read_sql_query(f"SELECT COUNT(*) as cnt FROM {table}", conn)
            total_rows = count_df.iloc[0]['cnt']
            print(f"📈 总数据量: {total_rows} 行")
            
            if total_rows > 0:
                # 智能排序：如果有 timestamp 或 created_at，则按最新时间倒序
                order_clause = ""
                sample_df = pd.read_sql_query(f"SELECT * FROM {table} LIMIT 1", conn)
                cols = sample_df.columns.tolist()
                
                if 'timestamp' in cols:
                    order_clause = "ORDER BY timestamp DESC"
                elif 'created_at' in cols:
                    order_clause = "ORDER BY created_at DESC"
                elif 'published_ts' in cols:
                    order_clause = "ORDER BY published_ts DESC"
                elif 'id' in cols:
                    order_clause = "ORDER BY id DESC"
                    
                # 提取最新 5 条记录
                df = pd.read_sql_query(f"SELECT * FROM {table} {order_clause} LIMIT 5", conn)
                
                # 打印字段名
                print(f"🏷️  字段结构: {', '.join(cols)}")
                # 打印数据预览
                print(df.to_markdown(index=False))
            else:
                print(" 🈳 (空表)")
            
            print("-" * 60)
            
    except Exception as e:
        print(f"❌ 数据库读取异常: {e}")
    finally:
        conn.close()
        print("\n✅ 全域扫描完毕。")

if __name__ == "__main__":
    # 为了让 pandas 输出对齐更好看
    pd.set_option('display.max_columns', None)
    pd.set_option('display.width', 1000)
    pd.set_option('display.unicode.ambiguous_as_wide', True)
    pd.set_option('display.unicode.east_asian_width', True)
    
    view_all_tables()