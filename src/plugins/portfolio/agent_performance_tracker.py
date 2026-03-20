import logging
import asyncio
import json
import sqlite3
import os
from pathlib import Path
from typing import Dict, Any

from src.core.component import BaseComponent
from src.plugins.strategies.components.dynamic_weight_controller import DynamicWeightController

logger = logging.getLogger("Agent纪委")

class AgentPerformanceTracker(BaseComponent):
    """
    ⚖️ 探员战绩与胜率结算纪委 (Agent Performance Tracker)
    职责:
    1. 监听数据库，寻找已平仓 (PnL 落地) 且尚未打分的决策记忆。
    2. 执行 Reward Matrix 数学矩阵，精确到每一个探员的历史站队。
    3. 调用 DynamicWeightController 执行奖惩。
    """
    plugin_id = "AgentPerformanceTracker"
    
    def on_init(self) -> None:
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        self.db_path = os.path.join(project_root, "data", "quant_system.db")
        if not os.path.exists(self.db_path):
            self.db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
            
        self.weight_controller = DynamicWeightController(self.db_path, alpha=0.15)
        self._running = False
        self._monitor_task = None

    async def startup(self) -> None:
        self._running = True
        self._init_db_schema()
        logger.info("⚖️ [纪委委员会] 已上线。RL 神经反馈闭环启动。")
        self._monitor_task = asyncio.create_task(self._audit_loop())

    async def shutdown(self) -> None:
        self._running = False
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        logger.info("⚖️ [纪委委员会] 下线。")

    def _init_db_schema(self):
        """确保 ai_decision_memory 表有打分标记列"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                # 尝试热更新字段，如果已存在则报错会静默捕获
                conn.execute("ALTER TABLE ai_decision_memory ADD COLUMN rl_scored INTEGER DEFAULT 0")
                conn.commit()
        except sqlite3.OperationalError:
            pass # 字段已存在

    async def _audit_loop(self):
        """后台异步巡检机制：每 5 分钟审计一次"""
        await asyncio.sleep(10) # 延迟启动，避免抢占主线程资源
        while self._running:
            try:
                await self._perform_audit()
            except Exception as e:
                logger.error(f"❌ 纪委审计异常: {e}", exc_info=True)
            await asyncio.sleep(300) # 每 5 分钟审计一次

    async def _perform_audit(self):
        """执行独立审计 (The Audit)"""
        # 查询条件：已经产生了非 0 的绝对盈亏，且 rl_scored 为 0 (未被打分)
        query = """
            SELECT event_id, symbol, action, features_json, pnl_percentage 
            FROM ai_decision_memory 
            WHERE rl_scored = 0 
            AND pnl_percentage IS NOT NULL 
            AND ABS(pnl_percentage) > 0.00001
        """
        
        def fetch_unscored():
            with sqlite3.connect(self.db_path) as conn:
                return conn.execute(query).fetchall()
                
        rows = await asyncio.to_thread(fetch_unscored)
        if not rows:
            return
            
        logger.info(f"🔍 [纪委行动] 截获 {len(rows)} 笔已落地的历史交割单，正在执行 RL 审计...")
        
        for row in rows:
            event_id, symbol, actual_action, features_json_str, pnl_pct = row
            
            try:
                features = json.loads(features_json_str)
                agent_votes = features.get("agent_votes", {})
            except Exception:
                agent_votes = {}
                
            if not agent_votes:
                self._mark_as_scored(event_id)
                continue
                
            is_profit = pnl_pct > 0
            
            # 🧮 遍历当时每个探员的选票，应用 Reward Matrix
            for agent_name, raw_vote in agent_votes.items():
                vote_str = str(raw_vote).upper()
                agent_vote = "HOLD"
                
                # 模糊意图匹配 (因为探员可能返回了一大段带有 SELL 字眼的理由)
                if "<VETO_EXECUTED>" in vote_str or "SELL" in vote_str:
                    agent_vote = "SELL"
                elif "<STRONG_OVERRIDE_BUY>" in vote_str or "BUY" in vote_str:
                    agent_vote = "BUY"
                    
                reward = 0.0
                if is_profit:
                    # 场景 A (赚钱了)
                    if agent_vote == actual_action:
                        reward = 1.0   # 🏆 精准命中
                    elif agent_vote == "HOLD":
                        reward = -0.2  # ⚠️ 错失良机
                    else:
                        reward = -1.0  # 💥 严重误判 (反向站队)
                else:
                    # 场景 B (亏钱了)
                    if agent_vote != actual_action and agent_vote != "HOLD":
                        reward = 1.0   # 👑 真理掌握在少数人手中 (逆势看对)
                    elif agent_vote == "HOLD":
                        reward = 0.5   # 🛡️ 成功避险
                    else:
                        reward = -1.5  # 🩸 血亏严惩 (瞎指挥)
                        
                # 将算分结果丢给权重引擎
                new_weight = self.weight_controller.apply_reward(agent_name, reward)
                logger.debug(f"⚖️ [判决] {agent_name} | 票:{agent_vote} -> 真:{actual_action} | 盈亏:{pnl_pct:.2f}% | 得分:{reward:+.1f} | 新权重:{new_weight:.2f}")

            # 标记该案卷已结案
            self._mark_as_scored(event_id)

    def _mark_as_scored(self, event_id: str):
        """将事件打上纪委结案钢印"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("UPDATE ai_decision_memory SET rl_scored = 1 WHERE event_id = ?", (event_id,))
                conn.commit()
        except Exception as e:
            logger.error(f"⚠️ 结案钢印盖章失败: {e}")