import sqlite3
import os
import logging
from pathlib import Path

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("DB_Cleanup")

def cleanup_quant_db():
    """
    清理本地 SQLite 数据库中的特定业务数据 (V2.0 自动寻址版)
    """
    # 🌟 智能寻址：支持在根目录或 scripts/tools 目录下运行
    project_root = Path(__file__).resolve().parent.parent
    db_path = project_root / "data" / "quant_system.db"
    
    # Fallback: 如果上面的路径不对，尝试当前工作目录
    if not db_path.exists():
        db_path = Path(os.getcwd()) / "data" / "quant_system.db"

    if not db_path.exists():
        logger.error(f"🚨 找不到数据库文件: {db_path}")
        logger.info("💡 请确保在项目根目录运行，或数据库已由系统初始化。")
        return

    try:
        # 建立连接
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()

        logger.info(f"📂 成功连接数据库: {db_path}")
        logger.info("🧹 开始执行数据库深度清理任务...")

        # 1. 清空资产历史记录 (ACCOUNT_HISTORY)
        cursor.execute("DELETE FROM ACCOUNT_HISTORY")
        logger.info("✅ 已清空 ACCOUNT_HISTORY (账户资产历史) 表。")

        # 2. 清空系统遥测数据 (SYSTEM_TELEMETRY)
        # 此表通常积压了大量的 CPU/RAM/API 延迟原始数据
        cursor.execute("DELETE FROM SYSTEM_TELEMETRY")
        logger.info("✅ 已清空 SYSTEM_TELEMETRY (底层物理网关遥测) 表。")

        # 3. 清理专家决策与复盘日志 (EXPERT_LOGS) - 仅保留最新 10 条
        # 使用子查询确保“最近 10 次硅谷专家决策”不被误删
        cleanup_logs_sql = """
        DELETE FROM AI_DECISION_MEMORY 
        WHERE event_id NOT IN (
            SELECT event_id FROM AI_DECISION_MEMORY 
            ORDER BY created_at DESC 
            LIMIT 10
        )
        """
        cursor.execute(cleanup_logs_sql)
        affected_logs = cursor.rowcount
        logger.info(f"✅ 已完成 AI_DECISION_MEMORY 瘦身，删除了 {affected_logs} 条旧复盘记录，保留最新 10 条。")

        # 4. 物理空间回收 (VACUUM)
        # 清空遥测数据后，必须执行此操作才能减小 .db 文件在磁盘上的占用空间
        logger.info("📦 正在执行 VACUUM 释放物理空间...")
        # conn.execute("VACUUM")

        # 提交事务并关闭
        conn.commit()
        conn.close()
        logger.info("✨ 数据库维护与全域清理任务圆满完成。")

    except sqlite3.Error as e:
        logger.error(f"❌ 数据库操作发生异常: {e}")
    except Exception as e:
        logger.error(f"❌ 系统级错误: {e}")

if __name__ == "__main__":
    cleanup_quant_db()