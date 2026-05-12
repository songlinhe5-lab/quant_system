import os
import aiosqlite
import logging
from pathlib import Path
from typing import List, Dict, Any

logger = logging.getLogger("DynamicPool")

class DynamicDecisionPoolLoader:
    """
    动态决策池引擎：将 Qlib 选出的全市场最优进攻标的（广度），
    与当前的实际持仓（防守底仓）进行 UNION 融合，输出最小化集合供 LLM 深度政审。
    """
    
    def __init__(self, db_path: str = ""):
        if db_path:
            self.db_path = db_path
        else:
            project_root = Path(__file__).resolve().parent.parent.parent.parent
            self.db_path = os.path.join(project_root, "data", "quant_system.db")

    async def build_dynamic_decision_pool(self, target_trade_date: str, acc_id: str) -> List[Dict[str, Any]]:
        """
        构建当日的 LLM 决策池
        """
        sql = """
            -- 1. 进攻端: Qlib 刚刚推送的高分新信号
            SELECT symbol, ai_score AS qlib_score, 'NEW_SIGNAL' AS pool_type 
            FROM qlib_daily_alpha 
            WHERE trade_date = ? 
            
            UNION
            
            -- 2. 防守端: 当前真实持有头寸的标的
            SELECT symbol, 0.0 AS qlib_score, 'EXISTING_POSITION' AS pool_type 
            FROM account_positions 
            WHERE acc_id = ? AND abs(qty) > 0
        """
        
        logger.info(f"Building dynamic pool for {target_trade_date}, Account: {acc_id}")
        decision_pool = {}
        
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(sql, (target_trade_date, acc_id)) as cursor:
                    rows = await cursor.fetchall()
                    
                    for row in rows:
                        sym = row['symbol']
                        # 去重逻辑：如果该标的既是新信号也是现有持仓，优先保留带有 qlib_score (进攻特征) 的记录
                        if sym not in decision_pool or row['qlib_score'] > decision_pool[sym]['qlib_score']:
                            decision_pool[sym] = dict(row)
        except aiosqlite.OperationalError as e:
            if "no such table" in str(e).lower():
                logger.warning(f"⚠️ 决策池依赖的数据表尚未初始化，返回空池: {e}")
            else:
                logger.error(f"❌ 构造动态决策池时发生数据库错误: {e}")
        
        final_pool = list(decision_pool.values())
        logger.info(f"Dynamic Pool built with {len(final_pool)} symbols: {[s['symbol'] for s in final_pool]}")
        return final_pool
