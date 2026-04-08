import logging
import asyncio
import os
import json
import aiosqlite
from pathlib import Path
from typing import Dict, Any, Tuple, List
import inspect

from src.plugins.risk.rules import GlobalCircuitBreakerRule, LogicPositionRule, MacroRegimeRule, MarketTimeRule, MeetingCooldownRule, PenaltyBoxRule, PreFlightContext, TrendFilterRule, VolatilityWakeupRule

logger = logging.getLogger("ComplianceEngine")

class ComplianceRuleEngine:
    """
    负责统筹所有生命周期的拦截规则，并维护所有的冷却状态字典。
    (v7.0 DAG 并发极速 Fail-Fast + aiosqlite 中央存储版)
    """
    def __init__(self, config: dict):
        self.max_position_limit = config.get("max_position_limit", 100)
        self.meeting_cooldown = max(config.get("poll_interval", 300), 60.0)
        self.signal_cooldown = config.get("signal_cooldown", 60.0)
        self.ai_wakeup_threshold = 0.003
        
        self.last_meeting_time: Dict[str, float] = {}
        self.last_meeting_price: Dict[str, float] = {}
        self.last_signal_time: Dict[str, float] = {}
        
        # 🌟 Phase 5: 全局熔断状态机
        self.global_high_water_mark: float = 0.0
        self.global_halt_until: float = 0.0
        
        # 🌟 统一接入中央 quant_system.db
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        self.db_path = os.path.join(project_root, "data", "quant_system.db")
        if not os.path.exists(os.path.dirname(self.db_path)):
            self.db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
            
        self.pre_inference_pipeline: List[Any] = [
            GlobalCircuitBreakerRule(self), # 🌟 第一时间挂载全局宏观熔断
            MacroRegimeRule(),              # 🌟 新增：宏观大势物理镇压滤网，杜绝空仓时 BEAR_CRASH 无效刷屏
            MarketTimeRule(),
            VolatilityWakeupRule(self.ai_wakeup_threshold, self.last_meeting_price),
            MeetingCooldownRule(self.meeting_cooldown, self.last_meeting_time)
        ]
        
        self.post_decision_pipeline: List[Any] = [
            GlobalCircuitBreakerRule(self), # 🌟 双重兜底：发单前再查一次熔断
            MarketTimeRule(),
            PenaltyBoxRule(self.signal_cooldown, self.last_signal_time),
            LogicPositionRule(self.max_position_limit),
            TrendFilterRule()
        ]
        logger.info("⚖️ ComplianceRuleEngine (中央合规引擎) 组装完毕，并发 DAG 拦截网已就绪。")

    # ==========================================
    # 💽 aiosqlite 异步容灾机制引擎
    # ==========================================
    async def init_db(self):
        """🌟 异步初始化 SQLite WAL 数据库表结构"""
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute('''CREATE TABLE IF NOT EXISTS compliance_state
                                (key TEXT PRIMARY KEY, value TEXT)''')
                await db.commit()
        except Exception as e:
            logger.error(f"❌ 初始化合规数据库失败: {e}")

    async def load_state(self):
        """🌟 异步启动时从物理磁盘重塑内存状态机"""
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                async with db.execute("SELECT key, value FROM compliance_state") as cursor:
                    rows = await cursor.fetchall()
                    for k, v in rows:
                        # 🌟 致命 BUG 修复处：绝对禁止使用 = 直接赋值新对象！
                        # 必须原地清空并 update，以保证所有 Rule 内部的内存指针不断链！
                        if k == "last_meeting_time": 
                            self.last_meeting_time.clear()
                            self.last_meeting_time.update(json.loads(v))
                        elif k == "last_meeting_price": 
                            self.last_meeting_price.clear()
                            self.last_meeting_price.update(json.loads(v))
                        elif k == "last_signal_time": 
                            self.last_signal_time.clear()
                            self.last_signal_time.update(json.loads(v))
                        elif k == "global_high_water_mark": self.global_high_water_mark = float(v)
                        elif k == "global_halt_until": self.global_halt_until = float(v)
            if self.last_signal_time or self.last_meeting_time:
                logger.info("💾 [合规引擎] 已从核心数据库成功恢复冷却与小黑屋惩罚记忆。")
        except Exception as e:
            logger.error(f"❌ 读取合规状态记忆失败: {e}")

    async def _save_state(self):
        """🌟 异步瞬间物理落盘"""
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                await db.execute("REPLACE INTO compliance_state (key, value) VALUES (?, ?)", ("last_meeting_time", json.dumps(self.last_meeting_time)))
                await db.execute("REPLACE INTO compliance_state (key, value) VALUES (?, ?)", ("last_meeting_price", json.dumps(self.last_meeting_price)))
                await db.execute("REPLACE INTO compliance_state (key, value) VALUES (?, ?)", ("last_signal_time", json.dumps(self.last_signal_time)))
                await db.execute("REPLACE INTO compliance_state (key, value) VALUES (?, ?)", ("global_high_water_mark", str(self.global_high_water_mark)))
                await db.execute("REPLACE INTO compliance_state (key, value) VALUES (?, ?)", ("global_halt_until", str(self.global_halt_until)))
                await db.commit()
        except Exception as e:
            logger.debug(f"⚠️ 保存合规状态快照失败: {e}")
            
    # ==========================================
    # 🚨 Phase 5: 全局高水位线追踪与熔断判定
    # ==========================================
    def update_global_assets(self, total_assets: float, current_ts: float):
        if total_assets <= 0: return
        
        if total_assets > self.global_high_water_mark:
            self.global_high_water_mark = total_assets
            asyncio.create_task(self._save_state())
        elif self.global_high_water_mark > 0:
            drawdown = (self.global_high_water_mark - total_assets) / self.global_high_water_mark
            # 硬性阈值：回撤超过 8% 触发全局熔断
            if drawdown >= 0.08:
                if current_ts > self.global_halt_until:
                    self.global_halt_until = current_ts + 86400  # 熔断休眠 24 小时
                    logger.error(f"🚨🚨 [全局宏观熔断] 账户总净值回撤达 {drawdown*100:.2f}%！已强行拉下总电闸，全系统禁默 24 小时！")
                    asyncio.create_task(self._save_state())

    # ==========================================
    # 🚦 DAG 并发裁决流程
    # ==========================================
    async def evaluate_pre_inference(self, ctx: PreFlightContext) -> Tuple[bool, str]:
        return await self._run_dag_pipeline(self.pre_inference_pipeline, ctx)

    async def evaluate_post_decision(self, ctx: PreFlightContext) -> Tuple[bool, str]:
        return await self._run_dag_pipeline(self.post_decision_pipeline, ctx)

    async def _run_dag_pipeline(self, pipeline: List[Any], ctx: PreFlightContext) -> Tuple[bool, str]:
        if not pipeline: return True, "PASS"

        async def _run_rule(rule: Any) -> Tuple[bool, str]:
            if inspect.iscoroutinefunction(rule.evaluate): await rule.evaluate(ctx)
            else: rule.evaluate(ctx)
            
            if ctx.is_rejected: 
                # 🌟 终极防弹补丁：通过 Python 魔法属性强行提取类名，彻底杜绝缺少 name 属性导致的异常！
                safe_rule_name = getattr(rule, 'name', rule.__class__.__name__)
                return False, f"[{safe_rule_name}] {ctx.reject_reason}"
            return True, "PASS"

        tasks = [asyncio.create_task(_run_rule(rule)) for rule in pipeline]
        
        for coro in asyncio.as_completed(tasks):
            passed, reason = await coro
            if not passed:
                for t in tasks:
                    if not t.done(): t.cancel()
                return False, reason
        return True, "PASS"

    # ==========================================
    # 📡 触发异步保存
    # ==========================================
    def record_meeting(self, symbol: str, timestamp: float, price: float):
        self.last_meeting_time[symbol] = timestamp
        self.last_meeting_price[symbol] = price
        asyncio.create_task(self._save_state()) # 🌟 Fire-and-forget 异步保存

    def record_signal(self, symbol: str, timestamp: float):
        self.last_signal_time[symbol] = timestamp
        asyncio.create_task(self._save_state())
        
    def record_penalty(self, symbol: str, release_time: float):
        self.last_signal_time[symbol] = release_time
        asyncio.create_task(self._save_state())