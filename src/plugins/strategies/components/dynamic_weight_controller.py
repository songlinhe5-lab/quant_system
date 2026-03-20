import logging
import sqlite3
import time
from typing import Dict, Any, Optional, Tuple
import os

logger = logging.getLogger("WeightController")

class DynamicWeightController:
    """
    🎛️ 强化学习权重自适应器 (Dynamic Weight Controller - RL Engine)
    职责:
    1. 维护并在数据库中持久化各探员的动态权重 (Weight)。
    2. 基于纪委模块传来的 Reward 分数，使用 EMA 公式平滑更新权重。
    3. 执行“冰点休眠熔断”机制：剥夺劣迹探员的算力消耗权。
    """
    def __init__(self, db_path: str, alpha: float = 0.15):
        self.db_path = db_path
        self.alpha = alpha  # EMA 学习率
        self.w_min = 0.1    # 权重下限
        self.w_max = 1.5    # 权重上限
        self.sleep_threshold = 0.2  # 休眠触发红线
        self.sleep_duration = 86400 * 5  # 关禁闭 5 天 (秒)
        
        self.weights: Dict[str, float] = {}
        self.sleep_status: Dict[str, float] = {}  # agent_name -> 禁闭解除时间戳
        
        self._init_db()
        self._load_weights()

    def _init_db(self):
        """确保物理表中存在权重记录簿"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS ai_agent_weights (
                        agent_name TEXT PRIMARY KEY,
                        weight REAL NOT NULL,
                        wakeup_ts REAL DEFAULT 0,
                        updated_at REAL NOT NULL
                    )
                """)
                conn.commit()
        except Exception as e:
            logger.error(f"❌ 权重数据库初始化失败: {e}")

    def _load_weights(self):
        """系统冷启动时，从脑皮层(DB)恢复所有探员的权重与休眠状态"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute("SELECT agent_name, weight, wakeup_ts FROM ai_agent_weights")
                for row in cursor:
                    agent_name, weight, wakeup_ts = row
                    self.weights[agent_name] = weight
                    self.sleep_status[agent_name] = wakeup_ts
        except Exception as e:
            logger.error(f"⚠️ 权重读取异常: {e}")

    def get_weight(self, agent_name: str, default_weight: float = 0.8) -> float:
        """供 Swarm 调度器调用，获取探员当下的真实话语权"""
        now = time.time()
        wakeup_ts = self.sleep_status.get(agent_name, 0)
        
        # 1. 检查是否在禁闭期
        if now < wakeup_ts:
            return 0.0  # 权重剥夺为 0，Swarm 调度器将据此拦截其唤醒
            
        # 2. 如果禁闭期刚结束，恢复出厂设置，给予重新做人的机会
        if wakeup_ts > 0 and now >= wakeup_ts:
            logger.info(f"🌅 [{agent_name}] 禁闭期结束，恢复初始权重 {default_weight}。")
            self.sleep_status[agent_name] = 0
            self.apply_reward(agent_name, 0, force_reset=default_weight)
            return default_weight
            
        return self.weights.get(agent_name, default_weight)

    def apply_reward(self, agent_name: str, reward: float, force_reset: Optional[float] = None):
        """
        🧮 核心算法：EMA 权重更新 (Reward Penalty/Bonus)
        W_{t+1} = max(W_min, min(W_max, alpha * R_t + (1 - alpha) * W_t))
        """
        current_w = self.weights.get(agent_name, 0.8)
        now = time.time()
        
        if force_reset is not None:
            new_w = force_reset
        else:
            # 执行 EMA 衰减/奖赏
            new_w = self.alpha * reward + (1 - self.alpha) * current_w
            # 极值约束 (Clamp)
            new_w = max(self.w_min, min(self.w_max, new_w))
            
        self.weights[agent_name] = round(new_w, 3)
        
        # ❄️ 冰点休眠熔断判定
        wakeup_ts = 0.0
        if new_w < self.sleep_threshold:
            wakeup_ts = now + self.sleep_duration
            self.sleep_status[agent_name] = wakeup_ts
            logger.warning(f"❄️ [机制触发] {agent_name} 权重跌破红线 ({new_w})！已被物理静默 5 天。")
            
        # 物理落盘
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT INTO ai_agent_weights (agent_name, weight, wakeup_ts, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(agent_name) DO UPDATE SET
                        weight=excluded.weight,
                        wakeup_ts=excluded.wakeup_ts,
                        updated_at=excluded.updated_at
                """, (agent_name, self.weights[agent_name], wakeup_ts, now))
                conn.commit()
        except Exception as e:
            logger.error(f"⚠️ 权重持久化失败: {e}")
            
        return self.weights[agent_name]