import sqlite3
import os
from pathlib import Path

def clear_account_data(acc_id: str):
    print(f"🧹 正在启动 [账户物理粉碎机] | 目标账户: [{acc_id}]...")
    
    # 自动寻址：支持在根目录或 scripts 目录下运行
    project_root = Path(__file__).resolve().parent.parent
    db_path = os.path.join(project_root, "data", "quant_system.db")
    
    if not os.path.exists(db_path):
        db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
        if not os.path.exists(db_path):
            print(f"❌ 找不到数据库文件: {db_path}")
            return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # 核心表及其对应的账号字段名映射
    tables_to_clean = {
        "broker_accounts": "acc_id",
        "account_funds": "acc_id",
        "account_positions": "acc_id",
        "account_cash_flow": "acc_id",
        "account_trading_limits": "acc_id",
        "trade_ledger": "account_id",
        "account_history": "account_id"
    }

    try:
        # 开启外键约束（由于 broker_accounts 使用了 ON DELETE CASCADE，理论上删主表即可，但手动遍历更安全且方便统计）
        cursor.execute("PRAGMA foreign_keys = ON;")
        
        total_deleted = 0
        acc_id_int = int(acc_id) if acc_id.isdigit() else acc_id
        
        # 1. 遍历删除核心表数据
        for table, col_name in tables_to_clean.items():
            # 安全检查：确保表确实存在
            cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}';")
            if cursor.fetchone():
                # 同时兼容字符串和数字格式的 ID 探测
                cursor.execute(f"DELETE FROM {table} WHERE {col_name} = ? OR {col_name} = ?", (acc_id, acc_id_int))
                deleted_rows = cursor.rowcount
                total_deleted += deleted_rows
                if deleted_rows > 0:
                    print(f"  🗑️ 表 [{table:<25}] ➔ 删除了 {deleted_rows:3} 条记录。")

        # 2. 解绑 AI 决策记忆中的执行记录 (不删除 AI 记忆本身，只抹除它与该账户的物理执行映射)
        cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='ai_decision_memory';")
        if cursor.fetchone():
            cursor.execute(
                "UPDATE ai_decision_memory SET executed_account_id = NULL, executed_order_id = NULL "
                "WHERE executed_account_id = ? OR executed_account_id = ?", 
                (acc_id, acc_id_int)
            )
            updated_rows = cursor.rowcount
            if updated_rows > 0:
                print(f"  🔗 表 [{'ai_decision_memory':<25}] ➔ 解绑了 {updated_rows:3} 条执行回环记录。")

        # 提交事务
        conn.commit()
        print(f"\n✅ 粉碎完毕！共计物理删除 {total_deleted} 条底层数据。")
        print("💡 提示：如果 Dashboard 正在运行，请刷新页面以查看最新状态。")
        
    except Exception as e:
        conn.rollback()
        print(f"\n❌ 清理失败触发系统回滚: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    # 您可以在这里修改为任意想要清除的子账户 ID
    TARGET_ACCOUNT_ID = "824"
    
    # 执行清理确认
    confirm = input(f"⚠️ 警告: 您即将彻底抹除账户 {TARGET_ACCOUNT_ID} 的所有资金、持仓和流水记录！是否继续？(y/n): ")
    if confirm.lower() == 'y':
        clear_account_data(TARGET_ACCOUNT_ID)
    else:
        print("🛑 操作已取消。")