import logging
import asyncio
import os
import json
import sqlite3
import math
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict

import aiosqlite

from src.core.component import BaseComponent
from src.core.models import FillEvent, TickEvent, SignalEvent, ActionType
from src.plugins.domain_events import MarketHistoryEvent, PenaltyBoxEvent
from src.plugins.domain_ports import IPortfolioService

logger = logging.getLogger("DynamicRiskManager")

@dataclass
class PositionRiskState:
    """单笔持仓的动态风控状态机"""
    symbol: str
    direction: str          
    entry_price: float      
    entry_atr: float        
    position_qty: float       
    highest_price: float    
    lowest_price: float     
    bars_held: int = 0      
    break_even_activated: bool = False  
    scale_out_activated: bool = False   # 🌟 Phase 4: 阶梯锁润标记
    is_liquidating: bool = False        # 🌟 修复: 标记清仓中，防止重复触发

class DynamicRiskManager(BaseComponent):
    """
    ⚔️ 动态风控与追踪止盈止损引擎 (v7.0 物理状态机容灾版)
    包含：单向棘轮止损、阶梯保本、时间耗散、指数退避惩罚箱。
    新增：异步后台 SQLite WAL 落盘系统，防断电失忆。
    """
    plugin_id = "DynamicRiskManager"

    def on_init(self) -> None:
        # 🌟 核心升级：利用基类的魔法属性，直接从 yaml 获取专属配置，并提供默认值兜底
        cfg = self.plugin_config
        
        self.atr_multiplier = cfg.get("atr_multiplier", 2.0)       # 追踪止损宽松度 (默认2倍 ATR)
        self.break_even_rr = cfg.get("break_even_rr", 1.0)         # 触发保本的盈亏比 (默认1R)
        self.scale_out_rr = cfg.get("scale_out_rr", 2.0)           # 🌟 锁润抛出线 (默认 2倍风险)
        self.max_hold_bars = cfg.get("max_hold_bars", 24)          # 熬过多少根K线强制耗散平仓 (默认24)
                
        # 将连亏惩罚时间也纳入配置管理 (单位：小时)
        self.penalty_level_1 = cfg.get("penalty_level_1_hours", 4) * 3600
        self.penalty_level_2 = cfg.get("penalty_level_2_hours", 24) * 3600
        self.penalty_level_3 = cfg.get("penalty_level_3_hours", 168) * 3600  # 7天
        
        self.active_states: Dict[str, PositionRiskState] = {}
        self.latest_atr: Dict[str, float] = {}
        
        # 🌟 维度 A：连亏追踪器 {symbol: [timestamp1, timestamp2...]}
        self.loss_counter: Dict[str, List[float]] = {}
        
        # 🌟 持久化机制底层资源
        self._running = False
        self._save_task = None
        
        # 🌟 对接全局主数据库 quant_system.db
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        self.db_path = os.path.join(project_root, "data", "quant_system.db")
        if not os.path.exists(os.path.dirname(self.db_path)):
            self.db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    # ==========================================
    # 💽 SQLite WAL 容灾机制引擎
    # ==========================================
    async def _init_db(self):
        """🌟 异步初始化数据库表结构"""
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA foreign_keys=ON;")
                await db.execute("PRAGMA synchronous=NORMAL;")
                await db.execute('''CREATE TABLE IF NOT EXISTS dynamic_risk_state
                                (key TEXT PRIMARY KEY, value TEXT)''')
                await db.commit()
        except Exception as e:
            logger.error(f"❌ 初始化风控数据库失败: {e}")

    async def _load_state(self):
        """🌟 异步从物理磁盘重塑内存状态机"""
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                async with db.execute("SELECT key, value FROM dynamic_risk_state") as cursor:
                    rows = await cursor.fetchall()
                    for k, v in rows:
                        if k == "active_states":
                            states_dict = json.loads(v)
                            for sym, state_data in states_dict.items():
                                self.active_states[sym] = PositionRiskState(**state_data)
                        elif k == "loss_counter":
                            self.loss_counter = json.loads(v)
            if self.active_states or self.loss_counter:
                logger.info(f"💾 [风控管家] 已从核心数据库成功恢复 {len(self.active_states)} 个追踪止损状态机与连亏记忆。")
        except Exception as e:
            logger.error(f"❌ 读取风控状态快照失败: {e}")

    async def _save_state(self):
        """🌟 异步执行实际物理落盘，彻底告别阻塞"""
        try:
            async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
                states_dict = {sym: asdict(state) for sym, state in self.active_states.items()}
                await db.execute("REPLACE INTO dynamic_risk_state (key, value) VALUES (?, ?)", ("active_states", json.dumps(states_dict)))
                await db.execute("REPLACE INTO dynamic_risk_state (key, value) VALUES (?, ?)", ("loss_counter", json.dumps(self.loss_counter)))
                await db.commit()
        except Exception as e:
            logger.debug(f"⚠️ 守护线程保存风控状态失败: {e}")

    async def _state_sync_loop(self):
        """后台持久化守护循环：每 5 秒物理克隆内存状态机到 SQLite"""
        while self._running:
            await asyncio.sleep(5)
            await self._save_state()  # 直接 await 异步方法

    # ==========================================
    # ⚙️ 生命周期与风控组件钩子
    # ==========================================
    async def startup(self) -> None:
        await self._init_db()     # 🌟 必须加上 await
        await self._load_state()  # 🌟 必须加上 await
        
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(MarketHistoryEvent, self._update_bars_held)
        
        self._running = True
        # 🌟 点火：挂载后台持久化守护循环
        self._save_task = asyncio.create_task(self._state_sync_loop())
        logger.info("⚔️ 动态风控引擎已挂载！三维防锯齿装甲 (内含 SQLite 容灾系统) 就绪。")

    async def shutdown(self) -> None:
        self._running = False
        if self._save_task and not self._save_task.done():
            self._save_task.cancel()
            
        # 关机前执行最后一次安全强制落盘
        await self._save_state()
        
        self.event_bus.unsubscribe(TickEvent, self.on_tick)
        self.event_bus.unsubscribe(FillEvent, self.on_fill)
        self.event_bus.unsubscribe(MarketHistoryEvent, self._update_bars_held)

    def _get_portfolio(self) -> Optional[IPortfolioService]:
        return getattr(self.context, 'portfolio', None)

    async def on_fill(self, event: FillEvent):
        port = self._get_portfolio()
        if not port: return
        
        symbol = event.symbol
        current_qty = port.get_global_symbol_qty(symbol)
        
        if current_qty == 0:
            if symbol in self.active_states:
                del self.active_states[symbol]
                logger.info(f"🛡️ [风控解除] {symbol} 仓位已清零，停止动态追踪。")
            return

        if symbol not in self.active_states and current_qty > 0:
            # 🌟 修复：直接使用 FillEvent 的成交价作为风控基准价，解除对 Portfolio 未定义接口的强耦合
            avg_price = getattr(event, 'filled_price', 0.0)
            atr = self.latest_atr.get(symbol, avg_price * 0.015) 
            
            self.active_states[symbol] = PositionRiskState(
                symbol=symbol, direction="LONG", entry_price=avg_price,
                entry_atr=atr, position_qty=current_qty,
                highest_price=avg_price, lowest_price=avg_price
            )
            logger.info(f"🎯 [风控锁定] 识别到 {symbol} 新建仓位 (均价 {avg_price:.2f} | ATR基准 {atr:.2f})，启动追踪止损雷达。")

    async def _update_bars_held(self, event: MarketHistoryEvent):
        """依靠 K 线事件更新持仓时间，用于时间耗散判断"""
        if event.symbol in self.active_states:
            self.active_states[event.symbol].bars_held += 1

    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if symbol not in self.active_states: return
            
        current_price = event.entity.price
        if current_price <= 0: return
        
        # 兜底校验：如果检测到实际已无持仓，主动解除状态，防止幽灵止损
        port = self._get_portfolio()
        if port and port.get_global_symbol_qty(symbol) <= 0:
            del self.active_states[symbol]
            return
            
        state = self.active_states[symbol]
        
        # 1. 更新单向棘轮最高价 (只上不下)
        if current_price > state.highest_price:
            state.highest_price = current_price
            
        # 2. 计算当前动态止损线
        trailing_stop_price = state.highest_price - (self.atr_multiplier * state.entry_atr)
        
        # 3. 阶梯保本逻辑 (Break-Even)
        if not state.break_even_activated and (current_price - state.entry_price) >= state.entry_atr * self.break_even_rr:
            state.break_even_activated = True
            logger.info(f"🛡️ [保本激活] {symbol} 达成 1R 盈利，止损线强制上移至建仓价！立于不败之地。")
            
        if state.break_even_activated:
            break_even_price = state.entry_price * 1.002 # 加 0.2% 覆盖手续费滑点
            trailing_stop_price = max(trailing_stop_price, break_even_price)
            
        # 🌟 3.5 阶梯锁润逻辑 (Phase 4: Scale-Out 2R)
        if not state.scale_out_activated and (current_price - state.entry_price) >= state.entry_atr * self.scale_out_rr:
            state.scale_out_activated = True
            logger.info(f"💰 [阶梯锁润] {symbol} 达成 {self.scale_out_rr}R 爆发式盈利！触发 50% 减仓锁润指令。")
            await self._execute_scale_out(symbol, current_price, f"Scale-Out {self.scale_out_rr}R Target Reached")


        # 💥 4. 触发止损击杀！
        if current_price <= trailing_stop_price:
            logger.warning(
                f"💥 [追踪止损触发] {symbol} 现价 {current_price:.2f} 跌穿动态防线 {trailing_stop_price:.2f}！\n"
                f"   ├─ 建仓价: {state.entry_price:.2f} | 曾达最高: {state.highest_price:.2f}\n"
                f"   └─ 执行：强制市价清仓，保住本金/利润！"
            )
            await self._execute_liquidation(symbol, current_price, "Trailing_Stop_Loss")
            return

        # 💥 5. 触发时间耗散离场法则！
        if state.bars_held >= self.max_hold_bars:
            if current_price < state.entry_price + (state.entry_atr * 0.5):
                logger.warning(f"⏳ [时间耗散触发] {symbol} 耗时达 {state.bars_held} 根K线未能脱离成本区。放弃死守，强制平仓！")
                await self._execute_liquidation(symbol, current_price, "Time_Decay_Exit")
                return
            
    # 🌟 新增：部分锁润减仓指令 (不会清除 active_states)
    async def _execute_scale_out(self, symbol: str, price: float, reason: str):
        port = self._get_portfolio()
        if not port: return
        qty = port.get_global_symbol_qty(symbol)
        if qty <= 1: return # 数量太少不足以分批
        
        sell_qty = max(1, int(qty * 0.5)) # 精准砍去一半
        now = self.context.now_ts
        sig = SignalEvent(
            timestamp=now, source_plugin=self.plugin_id, symbol=symbol, action=ActionType.SELL, 
            suggested_quantity=sell_qty, confidence_score=100.0, rationale=f"Risk Protocol: {reason}",
            price=price, order_type="MARKET", algo_name="NONE"
        )
        self.event_bus.publish(sig)

    async def _execute_liquidation(self, symbol: str, price: float, reason: str):
        if symbol in self.active_states:
            del self.active_states[symbol]
            
        port = self._get_portfolio()
        if not port: return
        qty = port.get_global_symbol_qty(symbol)
        if qty <= 0: return

        now = self.context.now_ts
        
        # 1. 优先发送市价强平指令，斩断物理敞口
        sig = SignalEvent(
            timestamp=now, source_plugin=self.plugin_id,
            symbol=symbol, action=ActionType.SELL, suggested_quantity=qty,      
            confidence_score=100.0, rationale=f"System Risk Protocol Triggered: {reason}",
            price=price, order_type="MARKET", algo_name="NONE"
        )
        self.event_bus.publish(sig)
        
        # ==========================================
        # 🌟 维度 A：连亏计算与指数退避惩罚
        # ==========================================
        history = self.loss_counter.get(symbol, [])
        # 清理 24 小时之前的亏损记录
        history = [ts for ts in history if now - ts < 86400]
        history.append(now)
        self.loss_counter[symbol] = history
        
        loss_count = len(history)
        if loss_count == 1:
            penalty_duration = 4 * 3600       # 首亏：冷静 4 小时
            box_reason = f"触发首次风控平仓 ({reason})，常规冷却 4 小时。"
        elif loss_count == 2:
            penalty_duration = 24 * 3600      # 连亏 2 次：封印 24 小时
            box_reason = f"24小时内连亏 2 次 ({reason})！触发指数退避，深层封印 24 小时。"
        else:
            penalty_duration = 7 * 24 * 3600  # 连亏 3 次及以上：彻底打入冷宫一周
            box_reason = f"🩸 剧烈警报：24小时内惨遭 3 次连杀！标的股性极度恶劣，封禁至下周！"
            
        logger.error(f"🟨 [指数退避惩罚] 发放黄牌！{symbol} {box_reason}")
        
        # 2. 核心联动：发射黄牌事件，把这个标的关进 AIAgentStrategy 的小黑屋
        self.event_bus.publish(PenaltyBoxEvent(
            timestamp=now, source_plugin=self.plugin_id,
            symbol=symbol, duration_seconds=penalty_duration, reason=box_reason
        ))