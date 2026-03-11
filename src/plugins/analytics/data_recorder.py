import json
import logging
from src.core.component import BaseComponent
from src.core.models import SignalEvent, FillEvent, PortfolioSnapshotEvent

logger = logging.getLogger("data_recorder")

class DataRecorder(BaseComponent):
    """全自动数据刻录机：监听总线事件，异步持久化落盘"""
    def on_init(self) -> None:
        pass

    async def startup(self):
        # 像一个史官一样，默默订阅所有需要被记录的事件
        self.event_bus.subscribe(SignalEvent, self.on_signal)
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        try: await self.context.db.execute("ALTER TABLE account_history ADD COLUMN positions TEXT DEFAULT '{}'")
        except Exception: pass
        try: await self.context.db.execute("ALTER TABLE account_history ADD COLUMN hk_assets REAL DEFAULT 0")
        except Exception: pass
        try: await self.context.db.execute("ALTER TABLE account_history ADD COLUMN us_assets REAL DEFAULT 0")
        except Exception: pass
        logger.info("💽 独立数据刻录机 (DataRecorder) 已启动，全天候监听并落盘...")

    async def shutdown(self):
        logger.info("💽 数据刻录机已安全脱钩。")

    # ==========================================
    # 1. 记录 AI 决策海马体
    # ==========================================
    async def on_signal(self, event: SignalEvent):
        if not (hasattr(self.context, 'db') and self.context.db):
            return
            
        try:
            # 你在策略里把 reason 和 features 打包进了 rationale_str
            # 这里我们优雅地解包出来
            rationale_data = json.loads(event.rationale) if event.rationale else {}
            reason_text = rationale_data.get("reason", "")
            market_context_str = json.dumps(rationale_data.get("features", {}), ensure_ascii=False)

            insert_sql = """
                INSERT INTO ai_decision_memory 
                (event_id, symbol, action, confidence, market_context, original_reasoning)
                VALUES (?, ?, ?, ?, ?, ?)
            """
            await self.context.db.execute(insert_sql, (
                event.event_id,
                event.symbol,
                event.action.name,
                event.confidence_score,
                market_context_str,
                reason_text
            ))
            logger.debug(f"💾 [记忆凝固] 捕获到信号总线事件，{event.symbol} 的决策已异步入库。")
            
        except Exception as e:
            logger.error(f"❌ [数据刻录] 记录 SignalEvent 失败: {e}", exc_info=True)

    # ==========================================
    # 2. 记录真实成交凭证
    # ==========================================
    async def on_fill(self, event: FillEvent):
        if not (hasattr(self.context, 'db') and self.context.db):
            return
            
        try:
            insert_sql = """
                INSERT INTO trade_ledger (order_id, symbol, action, price, qty, commission, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """
            commission = getattr(event, 'commission', 0.0)
            order_id = getattr(event, 'exchange_order_id', event.event_id)
            
            await self.context.db.execute(insert_sql, (
                order_id, event.symbol, event.action.name, 
                event.filled_price, event.filled_quantity, 
                commission, event.timestamp
            ))
            logger.debug(f"💾 [凭证落盘] 捕获到成交总线事件，{event.symbol} 的发票已存底。")
            
        except Exception as e:
            logger.error(f"❌ [数据刻录] 记录 FillEvent 失败: {e}", exc_info=True)

    # ==========================================
    # 3. 记录资金净值快照
    # ==========================================
    async def on_snapshot(self, event: PortfolioSnapshotEvent):
        if not (hasattr(self.context, 'db') and self.context.db):
            return
        
        # 🌟 把字典序列化为 JSON 字符串
        pos_str = json.dumps(event.positions) if hasattr(event, 'positions') else "{}"
        hk_a = getattr(event, 'hk_assets', 0.0)
        us_a = getattr(event, 'us_assets', 0.0)
            
        try:
            insert_sql = """
                INSERT INTO account_history (timestamp, total_assets, cash, positions_value, positions, hk_assets, us_assets)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """
            await self.context.db.execute(insert_sql, (
                event.timestamp, event.total_assets, event.cash, event.positions_value,
                pos_str,  # 👈 新增的持仓数据
                hk_a, us_a
            ))
        except Exception as e:
            logger.error(f"❌ [数据刻录] 记录 Snapshot 失败: {e}", exc_info=True)