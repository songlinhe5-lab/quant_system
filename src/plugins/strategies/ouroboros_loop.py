import logging
import asyncio
import aiosqlite
import json
import os
from typing import Dict, Any
from pathlib import Path

from src.core.component import BaseComponent
from src.core.models import ActionType, FillEvent

logger = logging.getLogger("OuroborosLoop")

class OuroborosEngine(BaseComponent):
    """
    🐍 衔尾蛇自我进化闭环引擎 (Phase 4 - 完全解耦配置版)
    监听平仓事件，计算真实物理盈亏，追溯历史 AI 决策，自动对探员(Agents)进行无情的降权与提权。
    """
    plugin_id = "OuroborosEngine"

    def on_init(self) -> None:
        # 🌟 接入基类魔法属性，实现 yaml 动态配置注入
        cfg = self.plugin_config
        self.learning_rate = cfg.get("learning_rate", 0.15)
        self.max_reward_limit = cfg.get("max_reward_limit", 5.0)
        self.min_weight = cfg.get("min_weight", 0.1)
        self.max_weight = cfg.get("max_weight", 3.0)
        
        # 🌟 对接全局主数据库 quant_system.db (兼容绝对与相对路径)
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        self.db_path = os.path.join(project_root, "data", "quant_system.db")
        if not os.path.exists(os.path.dirname(self.db_path)):
            self.db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
    async def startup(self) -> None:
        self.event_bus.subscribe(FillEvent, self.on_fill)
        logger.info("🐍 [The Ouroboros Loop] 衔尾蛇进化引擎已启动，全自动 Q-Learning 强化学习反射弧已连通。")

    async def shutdown(self) -> None:
        self.event_bus.unsubscribe(FillEvent, self.on_fill)

    async def on_fill(self, event: FillEvent):
        # 只有触发卖出平仓时，才启动战后清算与反射
        if event.action != ActionType.SELL:
            return

        symbol = event.symbol
        sell_price = getattr(event, 'filled_price', 0.0)
        if sell_price <= 0: return

        # 丢入异步后台处理，不阻碍交割主线程
        asyncio.create_task(self._process_reflection_and_reward(symbol, sell_price))

    async def _process_reflection_and_reward(self, symbol: str, sell_price: float):
        try:
            # 1. 物理穿越：查询数据库，揪出最后一笔针对该标的的 BUY 决策记录和当事探员们
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                cursor = await db.execute(
                    "SELECT features_json, price FROM ai_decision_memory WHERE symbol = ? AND action = 'BUY' ORDER BY created_at DESC LIMIT 1", 
                    (symbol,)
                )
                row = await cursor.fetchone()
                
            if not row: return
                
            features_json, buy_price = row
            if not features_json or buy_price <= 0: return
                
            features = json.loads(features_json)
            agent_votes = features.get("agent_votes", {})
            
            if not agent_votes: return

            # 2. 计算真实物理盈亏比 (无情的数据，不受 AI 嘴炮影响)
            pnl_pct = (sell_price - buy_price) / buy_price
            
            # 3. 物理绞肉机：直接修改 SQLite 中的探员兵器谱权重！
            await self._apply_reinforcement_learning(symbol, agent_votes, pnl_pct)

        except Exception as e:
            logger.error(f"❌ 衔尾蛇反射弧执行异常: {e}")

    async def _apply_reinforcement_learning(self, symbol: str, agent_votes: Dict[str, Any], pnl_pct: float):
        """直接操作数据库更新探员权重 (类似 Elo 排名变体)"""
        updates = []
        
        async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
            # 🌟 防御性建表：确保即便其他表还没建好，写入 agent_weights 也不会崩溃
            await db.execute('''CREATE TABLE IF NOT EXISTS agent_weights 
                              (agent_name TEXT PRIMARY KEY, weight REAL)''')
            
            for agent_name, vote in agent_votes.items():
                action = vote.get("action", "HOLD")
                confidence = float(vote.get("confidence", 0.0)) / 100.0
                
                # 滑头弃权者不奖不罚
                if action == "HOLD": continue
                    
                # 奖励值核算：看多做多且赚钱=正分；看多做多但亏钱=负分 (扣除权重)
                # 乘上 confidence 是因为探员叫得越欢，对错受到的奖惩越严厉！
                reward = pnl_pct * 100 * confidence if action == "BUY" else -pnl_pct * 100 * confidence
                reward = max(-self.max_reward_limit, min(self.max_reward_limit, reward)) # 限制单次极值
                
                # 获取当前权重
                cursor = await db.execute("SELECT weight FROM agent_weights WHERE agent_name = ?", (agent_name,))
                row = await cursor.fetchone()
                current_weight = float(row[0]) if row else 1.0
                
                # RL 更新公式
                new_weight = current_weight + (self.learning_rate * reward)
                new_weight = max(self.min_weight, min(self.max_weight, new_weight)) # 权重边界锁定
                
                updates.append((new_weight, agent_name))
                
                action_emoji = "🟢" if reward > 0 else "🔴"
                trend_emoji = "📈" if pnl_pct > 0 else "🩸"
                logger.info(f"🐍 [衔尾蛇进化] {symbol} {trend_emoji} 真实收益 {pnl_pct*100:.2f}% ➔ {agent_name} 曾强推 {action}，已被 {action_emoji} 调权: {current_weight:.2f} ➔ {new_weight:.2f}")

            # 批量物理级落盘
            if updates:
                for new_w, name in updates:
                    await db.execute("UPDATE agent_weights SET weight = ? WHERE agent_name = ?", (new_w, name))
                    # 补齐：如果是全新探员没有记录，则插入
                    cursor = await db.execute("SELECT changes()")
                    changes_row = await cursor.fetchone()
                    if changes_row is not None and changes_row[0] == 0:
                        await db.execute("INSERT INTO agent_weights (agent_name, weight) VALUES (?, ?)", (name, new_w))
                await db.commit()