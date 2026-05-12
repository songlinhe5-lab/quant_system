import json
import logging
import asyncio
from datetime import datetime, timezone, timedelta
import os
from typing import Any, Dict, List, OrderedDict

from src.core.models import FillEvent, PositionSyncEvent
from src.core.component import BaseComponent
from src.plugins.domain_events import CashFlowSyncRequestEvent, DecisionPnLUpdateEvent, EODSyncRequestEvent

logger = logging.getLogger("SettlementEngine")

class SettlementEngine(BaseComponent):
    """
    ===================================================================================
    🌌 Quant Empire - 统一清算与对账中心 (Settlement & Reconciliation Engine v6.6)
    ===================================================================================
    统一清算与对账中心 (Settlement & Reconciliation Engine)
    定位: 系统的中后台 (Middle/Back Office)。
    职责: 
    1. 负责每日的盘末绝对对账 (EOD Sync)。
    2. 🌟 负责每日盘后拉取绝对现金流水 (CashFlow Sync) 以便计算真实 TWRR 收益率。
    
    【核心策略与设计哲学】：
    1. 盘末对账守护 (EOD Reconciliation)
    每日定时拉取券商绝对真理，对齐本地影子状态机，彻底清扫内存漂移，并拉取真实资金流水。

    2. ⚖️ 实时 FIFO 盈亏撮合引擎 (FIFO Trade Matcher)
    - 实时监听总线上的 `FillEvent` 物理交割发票，在本地维护严密的 `settlement_fifo_queue` (先进先出敞口队列)。
    - 【多空双向支持】：
        * 当收到 SELL 交割单时：优先核销队列中的 BUY 敞口 (做多平仓)，计算真实的物理盈亏比例。若仍有剩余，则作为 SHORT 敞口压入队列 (裸卖空开仓)。
        * 当收到 BUY 交割单时：优先核销队列中的 SELL 敞口 (空头平仓)，计算真实物理盈亏比例。若仍有剩余，则作为 LONG 敞口压入队列 (做多开仓)。

    3. 🧠 时空溯源与神经觉醒 (RAG Awakening Feedback Loop)
    - 一旦平仓动作算出真实盈亏 (PnL%)，引擎会像“时空猎犬”一样，通过 `executed_order_id` 逆向找到当初下达该开仓指令的 AI 决策记忆 (`event_id`)。
    - 将真实的盈亏数据物理回写至 `ai_decision_memory` 库的 `pnl_percentage` 字段。
    - 这标志着该次决策彻底闭环！大模型将在盘后的复盘脚本中，品尝自己种下的真实利润或亏损，并提取真正的交易教训！
    ===================================================================================
    """
    plugin_id = "SettlementEngine"

    def on_init(self) -> None:
        self.is_running = False
        self._eod_cron_task = None
        # 🌟 彻底抛弃物理数据库直连，采用纯内存字典维护局部状态
        self.fifo_queue: Dict[str, List[Dict[str, Any]]] = {}
        # 🌟 新增：内存状态持久化路径与内部状态位
        self.state_file = "data/settlement_state.json"
        self.hk_synced_today = False
        self.us_synced_today = False
        
        # 🛡️ 核心防线：幂等性防重字典 (Idempotency LRU Cache)
        self._processed_fills = OrderedDict()
        
        # 🌟 优化新增：防抖任务锁，防止碎单 (Partial Fills) 密集成交导致频繁轰炸券商 API
        self._sync_tasks: Dict[str, asyncio.Task] = {}
            
    def _load_state(self):
        """🌟 启动结算：从本地加载未平仓敞口与对账状态，防止内存漂移"""
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r', encoding='utf-8') as f:
                    state = json.load(f)
                    self.fifo_queue = state.get("fifo_queue", {})
                                        
                    # 🌟 恢复防重状态，防止重启期间重放导致二次入账
                    processed_list = state.get("processed_fills", [])
                    for sig in processed_list:
                        self._processed_fills[sig] = True
                        
                    # 恢复对账标志位（仅当日期是今天时才恢复，防止隔夜旧状态污染）
                    last_date = state.get("last_date", "")
                    tz_utc_8 = timezone(timedelta(hours=8))
                    today_str = datetime.now(tz_utc_8).strftime('%Y-%m-%d')
                    
                    if last_date == today_str:
                        self.hk_synced_today = state.get("hk_synced_today", False)
                        self.us_synced_today = state.get("us_synced_today", False)
                        
                logger.info(f"📂 [启动结算] 成功恢复 {len(self.fifo_queue)} 个标的的未平仓敞口。")
            except Exception as e:
                logger.error(f"❌ 读取清算状态失败: {e}")
                
    def _save_state(self):
        """🌟 交易后/关机结算：将内存敞口与状态安全存盘"""
        try:
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            tz_utc_8 = timezone(timedelta(hours=8))
            today_str = datetime.now(tz_utc_8).strftime('%Y-%m-%d')
            
            state = {
                "fifo_queue": self.fifo_queue,
                "processed_fills": list(self._processed_fills.keys()),  # 🌟 防重缓存安全存盘
                "last_date": today_str,
                "hk_synced_today": self.hk_synced_today,
                "us_synced_today": self.us_synced_today
            }
            with open(self.state_file, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
                
            logger.debug("💾 [存盘结算] 内存敞口与对账状态已同步至本地 JSON。")
        except Exception as e:
            logger.error(f"❌ 保存清算状态失败: {e}")

    async def startup(self) -> None:
        self._load_state()  # 🌟 挂载历史记忆
        self.is_running = True
        
        # 🌟 核心订阅：实时监听所有物理交割单，触发纯内存撮合引擎
        self.event_bus.subscribe(FillEvent, self.on_fill)
        # 🌟 核心修复：挂载持仓同步事件，防止底仓失忆
        self.event_bus.subscribe(PositionSyncEvent, self.on_position_sync)
        logger.info("🧾 财务大管家 (Settlement Engine) 已就绪，接管全局对账与纯内存 FIFO 撮合机制！")
        
        if not self._eod_cron_task or self._eod_cron_task.done():
            self._eod_cron_task = asyncio.create_task(self._eod_sync_cron_loop())

    async def shutdown(self) -> None:
        # 🌟 核心订阅：实时监听所有物理交割单，触发纯内存撮合引擎
        self.event_bus.unsubscribe(FillEvent, self.on_fill)
        # 🌟 核心修复：挂载持仓同步事件，防止底仓失忆
        self.event_bus.unsubscribe(PositionSyncEvent, self.on_position_sync)
        self.is_running = False
        if self._eod_cron_task and not self._eod_cron_task.done():
            self._eod_cron_task.cancel()
        for task in self._sync_tasks.values():
            if not task.done():
                task.cancel()
        logger.info("🧾 财务大管家安全下线。")
        self._save_state()
        
    # ==========================================
    # 🩹 历史成本溯源注入 (Base Cost Injection)
    # ==========================================
    async def on_position_sync(self, event: PositionSyncEvent):
        """🌟 核心修复：基于真实持仓底座，修复本地 FIFO 队列的缺失"""
        try:
            for pos in event.positions:
                symbol = pos.get("symbol")
                real_qty = pos.get("qty", 0.0)
                avg_cost = pos.get("avg_cost", 0.0)
                side = pos.get("position_side", "LONG")

                if real_qty <= 0:
                    continue
                
                if symbol is not None:
                    if symbol not in self.fifo_queue:
                        self.fifo_queue[symbol] = []

                    queue = self.fifo_queue[symbol]

                # 计算本地队列里对应的方向敞口总量
                target_action = "BUY" if side == "LONG" else "SELL"
                local_qty = sum([q["unmatched_qty"] for q in queue if q["action"] == target_action])

                # 如果物理持仓大于本地记录，说明有历史存量底仓，我们需要为其“打补丁”
                if real_qty > local_qty:
                    gap_qty = real_qty - local_qty
                    queue.insert(0, { # 🌟 插入队首，作为最老的历史成本
                        "order_id": "HIST_SYNC_BASE",
                        "action": target_action,
                        "unmatched_qty": gap_qty,
                        "filled_price": avg_cost,
                        "timestamp": 0.0 # 设为0保证它是最先被核销的
                    })
                    logger.info(f"🔧 [对账修复] {symbol} 本地敞口断层。注入历史底仓发票: {gap_qty} 股 @ ${avg_cost:.2f}")

            # 存盘
            await asyncio.to_thread(self._save_state)

        except Exception as e:
            logger.error(f"💥 结算引擎处理持仓同步失败: {e}", exc_info=True)
            
    # ==========================================
    # ⚖️ 纯内存 FIFO 实时盈亏撮合引擎 (Memory Matcher)
    # ==========================================
    async def on_fill(self, event: FillEvent):
        """🌟 核心钩子：监听交割发票，触发内存核销与事件广播"""
        symbol = event.symbol
        action = event.action.name
        qty = float(event.filled_quantity)
        price = event.filled_price
        order_id = event.order_id
        timestamp = event.timestamp if event.timestamp is not None else self.context.now_ts
        
        # 🛡️ 核心防线：物理单号防重 (Idempotency Check)
        # 生成唯一签名: 订单号_方向_数量 (完美兼容碎单 Partial Fills)
        fill_sig = f"{order_id}_{action}_{qty}"
        if fill_sig in self._processed_fills:
            logger.warning(f"🛡️ [防重拦截] 侦测到重复的交割发票 {fill_sig}，已自动丢弃以防幽灵仓位膨胀！")
            return
            
        self._processed_fills[fill_sig] = True
        # LRU 机制：防止内存泄漏，仅维护最近 1000 条核销记录
        if len(self._processed_fills) > 1000:
            self._processed_fills.popitem(last=False)
        
        try:
            if action == "SELL":
                # 尝试核销多头买单 (SELL -> 消耗 BUY 敞口)
                await self._match_and_consume(symbol, "BUY", order_id, qty, price, timestamp, action)
            elif action == "BUY":
                # 尝试核销空头卖单 (BUY -> 消耗 SELL 敞口)
                await self._match_and_consume(symbol, "SELL", order_id, qty, price, timestamp, action)
            # 🌟 触发交易后的结算：每次撮合完毕后，异步存盘，防止程序突然崩溃导致账本丢失
            await asyncio.to_thread(self._save_state)
            
            # 🌟 优化修复：触发盘中实时对账！向底层网关下发强行拉取最新持仓快照的指令
            market = "US" if symbol.startswith("US.") else "HK"
            if market not in self._sync_tasks or self._sync_tasks[market].done():
                task = asyncio.create_task(self._delayed_sync(market))
                self._sync_tasks[market] = task
                logger.info(f"🔄 [盘中实时对账] 侦测到 {symbol} 成交，已触发 {market} 市场底层真实持仓快照同步！")
        except Exception as e:
            logger.error(f"💥 内存 FIFO 撮合引擎处理交割单 [{order_id}] 时崩溃: {e}", exc_info=True)
            
    async def _delayed_sync(self, market: str):
        """🌟 延迟 2 秒触发物理对账，等待底层券商清算落账，并合并密集碎单"""
        try:
            await asyncio.sleep(2.0)
            self.event_bus.publish(EODSyncRequestEvent(
                timestamp=self.context.now_ts, 
                source_plugin=self.plugin_id, 
                market=market
            ))
        finally:
            self._sync_tasks.pop(market, None)
            
    async def _match_and_consume(self, symbol: str, target_action: str, 
                                 current_order_id: str, current_qty: float, current_price: float, 
                                 timestamp: float, current_action: str):
        """执行纯内存的 FIFO 核销算法，计算盈亏，并向总线抛出物理更新指令"""
        
        if symbol not in self.fifo_queue:
            self.fifo_queue[symbol] = []
            
        queue = self.fifo_queue[symbol]
        
        # 1. 提取对手方所有敞口，并按时间严格排序保证先进先出
        target_queue = [q for q in queue if q["action"] == target_action]
        target_queue.sort(key=lambda x: x["timestamp"])
        
        remaining_qty = current_qty
        
        for q in target_queue:
            if remaining_qty <= 0:
                break
                
            target_order_id = q["order_id"]
            unmatched_qty = q["unmatched_qty"]
            target_price = q["filled_price"]
            
            consume_qty = min(unmatched_qty, remaining_qty)
            
            # 2. 计算真实物理盈亏比例 (PnL%)
            if target_action == "BUY":
                pnl_pct = (current_price - target_price) / target_price * 100.0
            else:
                pnl_pct = (target_price - current_price) / target_price * 100.0
                
            # 3. 🧠 痛觉剥离发射：彻底摒弃 DB 直连，向总线盲抛盈亏更新事件！
            pnl_event = DecisionPnLUpdateEvent(
                timestamp=self.context.now_ts,
                source_plugin=self.plugin_id,
                executed_order_id=target_order_id,
                pnl_pct=pnl_pct,
                model_name="SettlementEngine",
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0
            )
            self.event_bus.publish(pnl_event)
            
            logger.warning(f"⚖️ [内存 FIFO 撮合] {symbol} | 平仓单 {current_order_id} 成功核销 开仓单 {target_order_id} | "
                           f"数量: {consume_qty} | 真实收益率: {pnl_pct:+.2f}%")
            
            # 4. 更新内存 FIFO 队列的敞口余量
            q["unmatched_qty"] -= consume_qty
            remaining_qty -= consume_qty
            
        # 5. 清理已被完全核销的内存敞口
        self.fifo_queue[symbol] = [q for q in queue if q["unmatched_qty"] > 0.0001]
            
        # 6. 如果核销完毕后，这笔单子还有剩余 (如反向开仓，或首次开仓)，作为新敞口压栈
        if remaining_qty > 0.0001:
            self.fifo_queue[symbol].append({
                "order_id": current_order_id,
                "action": current_action,
                "unmatched_qty": remaining_qty,
                "filled_price": current_price,
                "timestamp": timestamp
            })
            logger.info(f"📥 [内存 FIFO 压栈] {symbol} 产生 {current_action} 新敞口: {remaining_qty} 股")

    # ==========================================
    # 🧹 盘末绝对对账守护 (EOD Reconciliation)
    # ==========================================
    async def _eod_sync_cron_loop(self):
        """每日盘末自动触发资金与持仓的绝对审计，彻底消除系统运行漂移"""
        logger.info("🕒 [EOD 守护] 盘末自动对账与审计巡逻已启动...")
        hk_synced_today = False
        us_synced_today = False
        
        while self.is_running:
            try:
                # 统一使用北京时间(东八区)作为判定基准
                tz_utc_8 = timezone(timedelta(hours=8))
                now = datetime.now(tz_utc_8)
                hm = now.hour * 100 + now.minute
                clearing_date_str = now.strftime('%Y-%m-%d')
                
                # 每天中午 12:00 准时重置当天的对账标志位
                if hm == 1200:
                    hk_synced_today = False
                    us_synced_today = False
                
                # 周末休市不产生漂移，无需审计，直接深度休眠
                if now.weekday() >= 5:
                    await asyncio.sleep(3600)
                    continue
                    
                # 🇭🇰 港股对账：北京时间 16:30 (港股 16:00 收市，留出半小时让底层数据结算)
                if hm == 1630 and not hk_synced_today:
                    logger.warning("🧹 [EOD 审计] 触发港股 (HK) 盘末绝对对账，强制清扫内存账本漂移！")
                    self.event_bus.publish(EODSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="HK"
                    ))
                    # 🌟 同步拉取当日现金流水
                    self.event_bus.publish(CashFlowSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="HK", clearing_date=clearing_date_str
                    ))
                    hk_synced_today = True
                    
                # 🇺🇸 美股对账：北京时间 06:00 (美股常规交易最晚到北京时间 05:00，设在 06:00 完美避开所有夏冬令时延后)
                if hm == 600 and not us_synced_today:
                    logger.warning("🧹 [EOD 审计] 触发美股 (US) 盘末绝对对账，强制清扫内存账本漂移！")
                    self.event_bus.publish(EODSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="US"
                    ))
                    # 🌟 同步拉取当日现金流水 (美股结算日期使用北京时间的当天日期亦可，富途底层支持宽泛查询)
                    self.event_bus.publish(CashFlowSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="US", clearing_date=clearing_date_str
                    ))
                    us_synced_today = True
                    
            except Exception as e:
                logger.error(f"❌ EOD 定时器检查异常: {e}")
                
            # 每 30 秒巡逻一次
            await asyncio.sleep(30)