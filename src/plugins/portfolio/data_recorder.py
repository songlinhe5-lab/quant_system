import os
import json
import logging
from pathlib import Path
from src.core.component import BaseComponent

# 🌟 核心引擎事件：底层的绝对真理与物理状态
from src.core.models import (
    SignalEvent, FillEvent, PortfolioSnapshotEvent, AccountSyncEvent, PositionSyncEvent
)

# 🌟 业务领域事件：微服务 RPC 通信
from src.plugins.domain_events import (
    MemoryQueryRequestEvent, MemoryQueryResponseEvent, NewsEvent, SystemTelemetryEvent  
)

from src.core.database import DatabaseManager

logger = logging.getLogger("DataRecorder")

class DataRecorder(BaseComponent):
    """
    机构级全自动数据刻录机 (v3.0 纯净事件驱动架构)
    作为事件总线最忠实的“旁观者”，静默地将关键流数据（成交、状态、信号、情报、硬件指标）录入 SQLite 供大屏使用。
    """
    def on_init(self) -> None:
        # 自动寻址挂载数据库
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        db_path = os.path.join(project_root, "data", "quant_system.db")
        self.db_manager = DatabaseManager(db_path)
        
        # 🚫 已彻底移除 self.context.plugins["DatabaseManager"] = self.db_manager 的违建强耦合！
        # 现在的 DataRecorder 是一座真正的孤岛，仅通过事件总线与外界通讯。

    async def startup(self):
        # 1. 订阅时序流事件 (Stream - 写入)
        self.event_bus.subscribe(SignalEvent, self.on_signal)
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        
        # 2. 订阅绝对真理状态同步事件 (State - 写入)
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.subscribe(PositionSyncEvent, self.on_position_sync)
        
        # 🌟 3. 订阅业务层发来的异步查询请求 (RPC Query - 读取)
        self.event_bus.subscribe(MemoryQueryRequestEvent, self.on_memory_query_request)
        self.event_bus.subscribe(NewsEvent, self.on_news) # 🌟 订阅情报流落盘
        
        self.event_bus.subscribe(SystemTelemetryEvent, self.on_telemetry) # 🖥️ 订阅硬件监控流
        logger.info("💽 数据刻录机 (DataRecorder v3.0) 已点火！全事件驱动读写分离管道已就绪。")

    async def shutdown(self):
        logger.info("💽 数据刻录机已安全脱钩。")
        
    async def on_news(self, event: NewsEvent):
        try:
            news_data = {
                "symbol": event.symbol,
                "title": event.title,
                "content": event.content,
                "translated_title": event.translated_title,       # 🌟 获取翻译字段
                "translated_content": event.translated_content,   # 🌟 获取翻译字段
                "source": getattr(event, 'source', 'Unknown'),
                "published_ts": getattr(event, 'published_ts', self.context.now_ts)
            }
            success = await self.db_manager.insert_market_news(news_data)
            if success:
                logger.debug(f"💾 [情报落盘] {event.symbol} 新闻已记录。")
        except Exception as e:
            logger.error(f"❌ [数据刻录] 入库 NewsEvent 失败: {e}")
            
    async def on_telemetry(self, event: SystemTelemetryEvent):
        """记录底层硬件与网络状态，供 Dashboard 大屏展现"""
        try:
            data = {
                "timestamp": event.timestamp,
                "cpu_usage": event.cpu_usage,
                "ram_usage": event.ram_usage,
                "api_latency": event.api_latency,
                "event_queue_size": event.event_queue_size
            }
            await self.db_manager.insert_system_telemetry(data)
        except Exception:
            pass

    # ==========================================
    # 🔍 数据查询服务 (Event-based RPC / 响应大脑 RAG 请求)
    # ==========================================
    async def on_memory_query_request(self, event: MemoryQueryRequestEvent):
        """
        拦截策略大脑等组件发来的查询请求，查库后通过 EventBus 将结果抛回。
        实现了业务逻辑与数据库底层的绝对物理隔离。
        """
        try:
            # 针对 AI RAG 记忆检索的专门路由
            if event.query_type == "RAG_LESSONS":
                logger.debug(f"🔍 [RPC 服务] 收到关联ID [{event.correlation_id}] 的 RAG 海马体检索请求...")
                
                query = "SELECT lesson_extracted, lesson_embedding, pnl_percentage FROM ai_decision_memory WHERE lesson_embedding IS NOT NULL"
                rows = await self.db_manager.fetch_all(query)
                
                # 组装响应事件，将数据抛回给总线
                response = MemoryQueryResponseEvent(
                    correlation_id=event.correlation_id,  # 🌟 原样奉还，供呼叫方核对身份
                    data=rows,
                    success=True,
                    error_msg="",
                    source_plugin="DataRecorder",
                    timestamp=self.context.now_ts
                )
                self.event_bus.publish(response)
                
        except Exception as e:
            logger.error(f"❌ [RPC 服务] 处理查询请求 {event.correlation_id} 失败: {e}", exc_info=True)
            # 失败时也必须抛回响应，防止调用方死锁挂起
            self.event_bus.publish(MemoryQueryResponseEvent(
                source_plugin="DataRecorder",
                timestamp=self.context.now_ts,
                correlation_id=event.correlation_id,
                data=[],
                success=False,
                error_msg=str(e)
            ))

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