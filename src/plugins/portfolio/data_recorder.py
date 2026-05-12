import os
import json
import logging
from pathlib import Path
import time
from typing import Dict, List, Optional
from src.core.component import BaseComponent

# 🌟 核心引擎事件：底层的绝对真理与物理状态
from src.core.models import (
    AIDecisionEvent, OrderEvent, SignalEvent, FillEvent, AccountSyncEvent, PositionSyncEvent
)

# 🌟 业务领域事件：微服务 RPC 通信
from src.plugins.domain_events import (
    AITokenUsageEvent, CashFlowSyncEvent, DecisionPnLUpdateEvent, MarginRatioSyncEvent, MemoryQueryRequestEvent, MemoryQueryResponseEvent, NewsEvent, PortfolioSnapshotEvent, SystemTelemetryEvent, TradingLimitSyncEvent  
)

from src.core.database import DatabaseManager

logger = logging.getLogger("DataRecorder")

class DataRecorder(BaseComponent):
    """
    机构级全自动数据刻录机 (v3.0 纯净事件驱动架构)
    作为事件总线最忠实的“旁观者”，静默地将关键流数据（成交、状态、信号、情报、硬件指标）录入 SQLite 供大屏使用。
    新增了现金流水、做空风控池与极限购买力的持久化能力。
    """
    plugin_id = "DataRecorder"
    
    def on_init(self) -> None:
        # 🌟 核心修复：必须退 4 层！从 __file__ 逐级向上 -> portfolio -> plugins -> src -> quant_system
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        db_dir = project_root / "data"
        db_dir.mkdir(parents=True, exist_ok=True)
        
        db_path = str(db_dir / "quant_system.db")
        logger.info(f"📂 [数据挂载] DataRecorder 指向物理数据库: {db_path}")
        self.db_manager = DatabaseManager(db_path)
        self._order_to_signal: Dict[str, str] = {}

    async def startup(self):
        # 1. 确保所有数据库表结构就绪 (含热修复)
        await self.db_manager.init_tables()
        
        # 1. 订阅时序流事件 (Stream - 写入)
        self.event_bus.subscribe(SignalEvent, self.on_signal)
        self.event_bus.subscribe(AIDecisionEvent, self.on_ai_decision)
        self.event_bus.subscribe(OrderEvent, self.on_order)               # 🌟 新增：监听订单生成以捕获血缘
        self.event_bus.subscribe(FillEvent, self.on_fill)
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        
        # 2. 订阅绝对真理状态同步事件 (State - 写入)
        self.event_bus.subscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.subscribe(PositionSyncEvent, self.on_position_sync)
        
        # 🌟 3. 订阅业务层发来的异步查询请求 (RPC Query - 读取)
        self.event_bus.subscribe(MemoryQueryRequestEvent, self.on_memory_query_request)
        self.event_bus.subscribe(NewsEvent, self.on_news) # 🌟 订阅情报流落盘
        
        self.event_bus.subscribe(SystemTelemetryEvent, self.on_telemetry) # 🖥️ 订阅硬件监控流
        self.event_bus.subscribe(AITokenUsageEvent, self.on_token_usage)  # 🌟 新增监听
        self.event_bus.subscribe(DecisionPnLUpdateEvent, self.on_decision_pnl) # 🌟 挂载监听
        
        # 🌟 3. 挂载 V6.5 专属财务与风控监听器
        self.event_bus.subscribe(CashFlowSyncEvent, self.on_cashflow_sync)
        self.event_bus.subscribe(TradingLimitSyncEvent, self.on_trading_limit_sync)
        self.event_bus.subscribe(MarginRatioSyncEvent, self.on_margin_ratio_sync)
        logger.info("💽 数据刻录机 (DataRecorder v3.0) 已点火！全事件驱动读写分离管道已就绪。")

    async def shutdown(self):
        # 1. 订阅时序流事件 (Stream - 写入)
        self.event_bus.unsubscribe(SignalEvent, self.on_signal)
        self.event_bus.unsubscribe(AIDecisionEvent, self.on_ai_decision)
        self.event_bus.unsubscribe(OrderEvent, self.on_order)               # 🌟 新增：监听订单生成以捕获血缘
        self.event_bus.unsubscribe(FillEvent, self.on_fill)
        self.event_bus.unsubscribe(PortfolioSnapshotEvent, self.on_snapshot)
        
        # 2. 订阅绝对真理状态同步事件 (State - 写入)
        self.event_bus.unsubscribe(AccountSyncEvent, self.on_account_sync)
        self.event_bus.unsubscribe(PositionSyncEvent, self.on_position_sync)
        
        # 🌟 3. 订阅业务层发来的异步查询请求 (RPC Query - 读取)
        self.event_bus.unsubscribe(MemoryQueryRequestEvent, self.on_memory_query_request)
        self.event_bus.unsubscribe(NewsEvent, self.on_news) # 🌟 订阅情报流落盘
        
        self.event_bus.unsubscribe(SystemTelemetryEvent, self.on_telemetry) # 🖥️ 订阅硬件监控流
        self.event_bus.unsubscribe(AITokenUsageEvent, self.on_token_usage)  # 🌟 新增监听
        self.event_bus.unsubscribe(DecisionPnLUpdateEvent, self.on_decision_pnl) # 🌟 挂载监听
        
        # 🌟 3. 挂载 V6.5 专属财务与风控监听器
        self.event_bus.unsubscribe(CashFlowSyncEvent, self.on_cashflow_sync)
        self.event_bus.unsubscribe(TradingLimitSyncEvent, self.on_trading_limit_sync)
        self.event_bus.unsubscribe(MarginRatioSyncEvent, self.on_margin_ratio_sync)
        logger.info("💽 数据刻录机已安全脱钩。")
        
    # ==========================================
    # 🏦 券商外围接口 (外部状态提取) - 核心补齐
    # ==========================================
    async def get_positions(self) -> List[str]:
        """
        【本地账本提取】直接从底层 SQLite 获取真实持仓 (异步协程)
        不再依赖 Broker API 网络请求，基于事件总线同步机制实现读写分离的毫秒级查询。
        """
        try:
            # 查询当前持仓中 数量不为0（包含做多与做空）的所有去重标的
            query = "SELECT DISTINCT symbol FROM account_positions WHERE qty != 0"
            res = await self.db_manager.fetch_all(query)
            
            # 从查询结果列表中解包符号
            positions = [row['symbol'] for row in res] if res else []
            
            logger.debug(f"📊 成功从本地账本拉取最新持仓雷达: {positions}")
            return positions
            
        except Exception as e:
            logger.error(f"🚨 请求本地持仓发生致命异常: {e}", exc_info=True)
            return []

    # ==========================================
    # 💾 SQLite 内部数据库接口 (RPC 读取层)
    # ==========================================
    async def get_today_screened_targets(self, top_n: int = 3, market: Optional[str] = None) -> List[str]:
        """
        【极速异步读取】获取今日量化盘前引擎筛选出的 Top 猎物
        由于底层采用了 aiosqlite，此方法必须是 async 的，防止阻塞主 EventLoop！
        支持通过 market 参数（如 "US" 或 "HK"）隔离提取，防止多市场排行串台。
        """
        # 使用 SystemContext 提供的统一时钟 (支持回测引擎的虚拟时间)
        today_str = self.context.now.strftime('%Y-%m-%d')
        
        # 委托给数据库 DAO 对象处理，将 market 穿透传递
        target_tickers = await self.db_manager.fetch_today_screened_targets(today_str, top_n, market)
        
        if not target_tickers:
            market_label = market if market else "ALL"
            logger.warning(f"⚠️ 数据库中未找到 [{today_str}] 市场 [{market_label}] 的盘前打分结果。可能是周末停盘或 ETL 任务失败。")
            
        return target_tickers
        
    async def on_news(self, event: NewsEvent):
        try:
            # 🌟 优化1：安全的时间戳处理
            # 防范上游 API 波动导致 published_ts 为空或类型异常，触发 TypeError 崩溃
            published_ts = getattr(event, 'published_ts', None)
            if not isinstance(published_ts, (int, float)):
                published_ts = time.time()
                
            # 计算真实延迟与实效性过滤 (6小时 = 21600秒)
            delay_seconds = int(time.time() - published_ts)
            is_stale = (delay_seconds > 21600)
            
            # 🌟 优化2：强化翻译字段的安全回退逻辑
            # 解决之前日志中 "DeepSeek 合并翻译异常" 导致该字段为 None 的问题
            trans_title = getattr(event, 'translated_title', None)
            trans_content = getattr(event, 'translated_content', None)
            
            data = {
                "symbol": getattr(event, 'symbol', 'UNKNOWN'),
                "title": getattr(event, 'title', ''),
                "content": getattr(event, 'content', ''),
                # 如果翻译失败（返回 None 或空串），强制回退使用原生英文，防止数据库存入 NULL
                "translated_title": trans_title if trans_title else getattr(event, 'title', ''),
                "translated_content": trans_content if trans_content else getattr(event, 'content', ''),
                "source": getattr(event, 'source', 'Unknown'),
                "published_ts": published_ts,
                "is_stale": 1 if is_stale else 0 # 🌟 新增字段方便后端过滤
            }
            success = await self.db_manager.insert_market_news(data)
            if success:
                status_icon = "📜" if is_stale else "🔥"
            logger.debug(f"💾 [{status_icon} 情报入库] {event.symbol} | 延迟: {int(time.time()-event.published_ts)}s")
        except Exception as e:
            # 🌟 优化4：增加 exc_info=True，在出错时能打印完整的错误堆栈，方便日后排查
            logger.error(f"❌ [数据刻录] NewsEvent 入库失败: {e}", exc_info=True)
            
    async def on_telemetry(self, event: SystemTelemetryEvent):
        """记录底层硬件与网络状态，供 Dashboard 大屏展现"""
        try:
            data = {
                "timestamp": event.timestamp,
                "cpu_usage": event.cpu_percent,
                "ram_usage": event.ram_percent,
                "net_latency_ms": event.net_latency_ms,  # 🌟 兼容旧字段，保持大屏稳
                "proc_latency_ms": event.proc_latency_ms,  # 🌟 兼容旧字段，保持大屏稳定定
                "queue_size": event.queue_size,
                "disk_usage": getattr(event, 'disk_usage', 0.0),    # 🌟 提取新指标
                "active_tasks": getattr(event, 'active_tasks', 0),  # 🌟 提取新指标
                "uptime_sec": getattr(event, 'uptime_sec', 0.0)     # 🌟 提取新指标
            }
            await self.db_manager.insert_system_telemetry(data)
        except Exception as e:
            logger.debug(f"遥测落盘静默失败: {e}")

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
        """记录当前资金账户快照 (Upsert 与时序追加)"""
        try:
            data = event.account_data.copy()
            # 1. 覆盖当前最新状态
            await self.db_manager.upsert_broker_account(data)
            # 2. 追加至时序历史用于画收益曲线
            data["timestamp"] = event.timestamp
            await self.db_manager.insert_account_history(data)
        except Exception as e:
            logger.debug(f"同步账户状态异常: {e}")

    async def on_position_sync(self, event: PositionSyncEvent):
        """完全覆盖当前账户持仓记录"""
        try:
            success = await self.db_manager.upsert_account_positions(event.account_id, event.positions)
            if success:
                logger.debug(f"⚖️ [绝对持仓] 账户 {event.account_id} 的真实持仓快照已覆写。")
        except Exception as e:
            logger.debug(f"同步持仓异常: {e}")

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
                "original_reasoning": rationale_data.get("reason", ""),
                "features": rationale_data.get("features", {})
            }
            
            success = await self.db_manager.insert_ai_memory(memory_data)
            if success:
                logger.debug(f"💾 [记忆凝固] {event.symbol} 的神经决策信号已封存至海马体。")
                
        except Exception as e:
            logger.debug(f"记录 AI 信号异常: {e}")
            
    async def on_ai_decision(self, event: AIDecisionEvent):
        """拦截大脑决策，刻录至 SQLite 形成海马体记忆"""
        # 将面向对象的 Event 解构为底层数据库需要的字典 (Dictionary) 格式
        """拦截大脑决策，刻录至 SQLite 并过滤系统异常产生的脏数据"""
        
        # 🌟 关键改进：识别并隔离“由于超时产生的假决策”
        is_system_failure = (event.confidence == 0.0 and "Error" in (event.original_reasoning or ""))
        
        if is_system_failure:
            logger.warning(f"🚨 [脏数据过滤] 标的 {event.symbol} 的决策因网络故障({event.original_reasoning})失效。仅保留审计日志，不进入 RAG 学习池。")
            # 依然记录到数据库以供审计，但在 features_json 中标记错误，供 Dashboard 过滤
            error_features = {"is_error": True, "error_msg": event.original_reasoning}
            memory_data = {
                "event_id": event.event_id,
                "source_plugin": event.source_plugin,
                "symbol": event.symbol,
                "action": "SYSTEM_ERROR", # 强制重标记动作
                "confidence": 0.0,
                "original_reasoning": event.original_reasoning,
                "features_json": json.dumps(error_features),
                "timestamp": event.timestamp
            }
        else:
            memory_data = {
                "event_id": event.event_id,
                "source_plugin": event.source_plugin,
                "symbol": event.symbol,
                "action": event.action,
                "confidence": event.confidence,
                "original_reasoning": event.original_reasoning,
                "features_json": event.features_json,
                "timestamp": event.timestamp
            }
        # 呼叫底层的数据库管家进行物理写入
        await self.db_manager.insert_ai_memory(memory_data)
            
    async def on_order(self, event: OrderEvent):
        """🌟 新增：拦截订单生成事件，建立 order_id -> signal_id 的血缘映射"""
        # 🌟 修复 2：向下兼容 KellyPositionSizer 发出的 source_signal_id，修复血缘断裂
        signal_id = getattr(event, 'signal_id', None) or getattr(event, 'source_signal_id', None)
        if event.event_id and signal_id:
            self._order_to_signal[event.event_id] = signal_id

    # ==========================================
    # 🧾 记录真实成交凭证 (Stream)
    # ==========================================
    async def on_fill(self, event: FillEvent):
        try:
            trade_data = {
                "order_id": event.order_id,
                "account_id": event.account_id,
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
                
            # 🌟 修复：通过内部缓存的映射表，找回该订单对应的 AI 信号源 ID
            signal_id = self._order_to_signal.get(event.order_id)
            if signal_id:
                await self.db_manager.update_ai_memory_execution(
                    signal_id, event.account_id, event.order_id
                )
                # 清理缓存，防止内存泄漏
                self._order_to_signal.pop(event.order_id, None)
                
        except Exception as e:
            logger.error(f"记录成交明细异常: {e}")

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
            
    async def on_token_usage(self, event: AITokenUsageEvent):
        """🌟 新增：记录真实 Token 审计开销"""
        try:
            data = {
                "timestamp": event.timestamp,
                "source_plugin": getattr(event, 'source_plugin', 'Unknown'), # 🌟 安全回退防丢参
                "model_name": event.model_name,
                "prompt_tokens": event.prompt_tokens,
                "completion_tokens": event.completion_tokens,
                "total_tokens": event.total_tokens
            }
            await self.db_manager.insert_ai_token_usage(data)
        except Exception as e:
            logger.error(f"❌ 落盘 Token 开销异常: {e}", exc_info=True) # 🌟 改为显式抛错，避免未来静默吞噬
            
    async def on_decision_pnl(self, event: DecisionPnLUpdateEvent):
        """🌟 接收 SettlementEngine 的心血结晶，异步存入物理数据库"""
        try:
            await self.db_manager.update_decision_pnl(event.executed_order_id, event.pnl_pct)
        except Exception as e:
            logger.error(f"❌ 写入 PnL 发生异常: {e}")
            
    # ==========================================
    # 🏦 V6.5 新增风控与财务路由处理器
    # ==========================================
    async def on_cashflow_sync(self, event: CashFlowSyncEvent):
        """记录底层券商返回的现金流结单凭证"""
        try:
            await self.db_manager.insert_account_cash_flow(event.cashflows)
        except Exception as e:
            logger.error(f"落盘现金流水异常: {e}")

    async def on_trading_limit_sync(self, event: TradingLimitSyncEvent):
        """更新个股的杠杆多空物理极限额度"""
        try:
            await self.db_manager.upsert_trading_limits(event.account_id, event.limits)
        except Exception as e:
            logger.error(f"落盘物理交易额度异常: {e}")

    async def on_margin_ratio_sync(self, event: MarginRatioSyncEvent):
        """更新个股的融券做空池和利息参数"""
        try:
            await self.db_manager.upsert_stock_margin_rates(event.rates)
        except Exception as e:
            logger.error(f"落盘融券风控数据异常: {e}")