import os
import json
import logging
from pathlib import Path
from src.core.component import BaseComponent
from src.core.models import SignalEvent, FillEvent, PortfolioSnapshotEvent, AccountSyncEvent, PositionSyncEvent
# 引入我们刚刚打造的全局数据库管家
from src.core.database import DatabaseManager

logger = logging.getLogger("DataRecorder")

class DataRecorder(BaseComponent):
    """
    机构级全自动数据刻录机 (v2.0 状态分离架构)
    监听总线事件，异步持久化落盘，所有底层 SQL 交由 DatabaseManager 处理。
    """
    def on_init(self) -> None:
        # 自动寻址挂载数据库
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        db_path = os.path.join(project_root, "data", "quant_system.db")
        self.db_manager = DatabaseManager(db_path)

    async def startup(self):
        # 像一个史官一样，默默订阅所有需要被记录的事件
        
        # 1. 订阅时序流事件 (Stream)
        self.event_bus.subscribe(SignalEvent, self.on_signal)
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        
        # 2. 订阅绝对真理状态同步事件 (State)
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.subscribe(PositionSyncEvent, self.on_position_sync)
        
        logger.info("💽 数据刻录机 (DataRecorder v2.0) 已点火！多账户高速存储管道已就绪。")

    async def shutdown(self):
        logger.info("💽 数据刻录机已安全脱钩。")

    # ==========================================
    # 🏦 记录资金账户与持仓快照 (State - 绝对真理)
    # ==========================================
    async def on_account_sync(self, event: AccountSyncEvent):
        """记录券商传回的账户绝对资产状态"""
        success = await self.db_manager.upsert_broker_account(event.account_data)
        if success:
            logger.debug(f"⚖️ [绝对账本] 账户 {event.account_data.get('account_id')} 资金状态已锚定。")

    async def on_position_sync(self, event: PositionSyncEvent):
        """记录券商传回的账户绝对持仓明细"""
        success = await self.db_manager.upsert_account_positions(event.account_id, event.positions)
        if success:
            logger.debug(f"⚖️ [绝对持仓] 账户 {event.account_id} 的真实持仓快照已覆写。")

    # ==========================================
    # 🧠 记录 AI 决策海马体 (Stream)
    # ==========================================
    async def on_signal(self, event: SignalEvent):
        try:
            # 优雅地解包 AI 的思维链与特征矩阵
            rationale_data = json.loads(event.rationale) if event.rationale else {}
            
            memory_data = {
                "event_id": event.event_id,
                "symbol": event.symbol,
                "action": event.action.name,
                "confidence": event.confidence_score,
                "reasoning": rationale_data.get("reason", ""),
                "features": rationale_data.get("features", {})
            }
            
            success = await self.db_manager.insert_ai_memory(memory_data)
            if success:
                logger.debug(f"💾 [记忆凝固] {event.symbol} 的神经决策信号已封存至海马体。")
                
        except Exception as e:
            logger.error(f"❌ [数据刻录] 记录 SignalEvent 失败: {e}", exc_info=True)

    # ==========================================
    # 🧾 记录真实成交凭证 (Stream)
    # ==========================================
    async def on_fill(self, event: FillEvent):
        try:
            trade_data = {
                "order_id": getattr(event, 'exchange_order_id', event.event_id),
                # 兼容处理：获取交易归属账户，如果无明确挂载，给个默认系统标识
                "account_id": getattr(event, 'account_id', 'SYSTEM_DEFAULT'), 
                "symbol": event.symbol,
                "action": event.action.name,
                "price": event.filled_price,
                "qty": event.filled_quantity,
                "commission": getattr(event, 'commission', 0.0),
                "timestamp": event.timestamp
            }
            
            success = await self.db_manager.insert_trade_ledger(trade_data)
            if success:
                logger.debug(f"💾 [发票落盘] {event.symbol} 的成交流水账单已存底。")
                
            # 🌟 回环对齐：如果这是 AI 触发的订单，把成交结果反写回记忆海马体
            signal_id = getattr(event, 'source_signal_id', None)
            if signal_id:
                await self.db_manager.update_ai_memory_execution(
                    event_id=signal_id, 
                    account_id=trade_data['account_id'], 
                    order_id=trade_data['order_id']
                )
                
        except Exception as e:
            logger.error(f"❌ [数据刻录] 记录 FillEvent 失败: {e}", exc_info=True)

    # ==========================================
    # 📈 记录资金净值快照 (Stream)
    # ==========================================
    async def on_snapshot(self, event: PortfolioSnapshotEvent):
        try:
            history_data = {
                "account_id": getattr(event, 'account_id', 'GLOBAL_PORTFOLIO'),
                "timestamp": event.timestamp,
                "total_assets": event.total_assets,
                "cash": event.cash,
                "buying_power": getattr(event, 'buying_power', event.cash),
                "positions_val": getattr(event, 'positions_value', 0.0)
            }
            
            success = await self.db_manager.insert_account_history(history_data)
            if success:
                logger.debug(f"📸 [净值快照] 账户资产曲线数据点已追加。")
                
        except Exception as e:
            logger.error(f"❌ [数据刻录] 记录 Snapshot 失败: {e}", exc_info=True)