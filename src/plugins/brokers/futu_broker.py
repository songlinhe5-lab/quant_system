from datetime import datetime
import json
import os
import logging
import asyncio
from typing import Any, Callable, Tuple, Dict, Optional, List
from dotenv import load_dotenv

# 导入 Futu SDK
from futu import (
    RET_ERROR,
    RET_OK,
    ModifyOrderOp,
    OpenSecTradeContext, # 🌟 核心升级：引入新版统一证券交易上下文
    SecurityFirm,        # 🌟 核心升级：引入券商标识枚举
    OpenQuoteContext,
    OrderStatus,
    OrderType,
    TrdEnv,
    TrdMarket,
    TrdSide,
    TradeDealHandlerBase,
    TradeOrderHandlerBase,
    Currency,
    AssetCategory,
    CashFlowDirection,
    Session,
    SubAccType
)
import futu
import pandas as pd

from src.plugins.domain_events import (
    EODSyncRequestEvent,
    CashFlowSyncRequestEvent,
    TradingLimitQueryRequestEvent,
    MarginRatioSyncRequestEvent,
    CashFlowSyncEvent,
    TradingLimitSyncEvent,
    MarginRatioSyncEvent,
    ValidAccountsSyncEvent
)
from src.core.component import BaseComponent
from src.core.models import (
    AccountSyncEvent, 
    ActionType,
    BaseEvent,
    CancelOrderEvent, 
    FillEvent, 
    OrderEvent, 
    OrderState, 
    OrderUpdateEvent, 
    PositionSyncEvent
)

load_dotenv(override=True)
logger = logging.getLogger("FutuBroker")

def align_hk_tick_size(price: float) -> float:
    """港股价位规整算法"""
    if price > 500: step = 0.50
    elif price > 100: step = 0.10
    elif price > 20: step = 0.05
    else: step = 0.01
    return round(round(price / step) * step, 3)

def safe_float(value, default=0.0):
    try:
        return float(value) if pd.notna(value) else default
    except (ValueError, TypeError):
        return default

# ==========================================
# 🔌 富途底层成交回报拦截器 (运行在独立 C++ 线程)
# ==========================================
class FutuDealHandler(TradeDealHandlerBase):
    """拦截富途底层的真实成交明细，并安全投递到主总线"""
    def __init__(self, broker):
        super().__init__()
        self.broker = broker

    def on_recv_rsp(self, rsp_pb):
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code == RET_OK:
            if isinstance(data, pd.DataFrame):
                for _, row in data.iterrows():
                    self._dispatch_fill(row)
            elif isinstance(data, list):
                for row in data:
                    self._dispatch_fill(row)
        return RET_OK, data

    def _dispatch_fill(self, row):
        symbol = row['code']
        fill_price = float(row['price'])
        fill_qty = int(row['qty'])
        order_id = str(row['order_id'])
        deal_id = str(row['deal_id'])
        direction = row['trd_side']
        
        try:
            raw_payload = row.to_dict() if hasattr(row, 'to_dict') else dict(row)
            
            log_dir = os.path.join(os.getcwd(), "logs", "order")
            os.makedirs(log_dir, exist_ok=True)
            
            file_id = deal_id if deal_id else order_id
            if file_id:
                file_path = os.path.join(log_dir, f"{file_id}.json")
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(raw_payload, f, ensure_ascii=False, indent=4)
        except Exception as e:
            logger.error(f"❌ 保存原始成交 JSON 失败: {e}")
        
        acc_id = str(row.get('acc_id', self.broker.acc_id))
        logger.info(f"🚀 [成交回报] 账户： {acc_id}")
        
        if hasattr(self.broker, 'loop') and not self.broker.loop.is_closed():
            self.broker.loop.call_soon_threadsafe(
                self.broker._publish_fill_event,
                symbol, fill_price, fill_qty, direction, order_id, deal_id, acc_id
            )

class OrderUpdateHandler(TradeOrderHandlerBase):
    """
    🌟 双擎兜底引擎 (Dual-Engine Fallback)
    防范 Deal 通道丢失。通过 PB 与 DF交叉验证，实现成交 100% 免疫丢失。
    """
    def __init__(self, broker_instance):
        super().__init__()
        self.broker = broker_instance

    def on_recv_rsp(self, rsp_pb):
        pb_status = OrderStatus.NONE
        try:
            if hasattr(rsp_pb, 's2c') and hasattr(rsp_pb.s2c, 'order'):
                pb_status = getattr(rsp_pb.s2c.order, 'orderStatus', OrderStatus.NONE)
        except Exception: pass

        ret_code, data = super().on_recv_rsp(rsp_pb)
        
        if ret_code != RET_OK or not isinstance(data, pd.DataFrame) or data.empty:
            return ret_code, data

        for _, row in data.iterrows():
            try:
                df_status_str = str(row.get('order_status', '')).upper()
                is_filled = ('FILLED' in df_status_str) or (int(pb_status) in [OrderStatus.FILLED_PART, OrderStatus.FILLED_ALL])

                final_fill_qty = int(safe_float(row.get('dealt_qty', 0.0)))
                final_fill_price = safe_float(row.get('dealt_avg_price', 0.0))
                final_order_id = str(row.get('order_id', ''))
                final_symbol = str(row.get('code', ''))
                final_acc_id = str(row.get('acc_id', self.broker.acc_id))
                
                df_trd_side = str(row.get('trd_side', 'BUY')).upper()
                final_direction = 'BUY' if 'BUY' in df_trd_side else 'SELL'
                
                state_map = {
                    'SUBMITTED': OrderState.SUBMITTED,
                    'FILLED_PART': OrderState.PARTIAL,
                    'FILLED_ALL': OrderState.FILLED,
                    'CANCELLED_ALL': OrderState.CANCELLED,
                    'CANCELLED_PART': OrderState.CANCELLED,
                    'FAILED': OrderState.FAILED,
                    'DELETED': OrderState.CANCELLED,
                    'REJECTED': OrderState.REJECTED
                }
                order_state = state_map.get(df_status_str, OrderState.PENDING)
                
                if hasattr(self.broker, 'loop') and not self.broker.loop.is_closed():
                    update_evt = OrderUpdateEvent(
                        timestamp=self.broker.context.now_ts,
                        source_plugin="FutuBroker",
                        account_id=final_acc_id,
                        order_id=final_order_id,
                        symbol=final_symbol,
                        action=ActionType.BUY if final_direction == 'BUY' else ActionType.SELL,
                        state=order_state,
                        filled_quantity=final_fill_qty,
                        total_quantity=int(safe_float(row.get('qty', 0.0))),
                        order_price=safe_float(row.get('price', 0.0)),
                        avg_price=final_fill_price
                    )
                    self.broker.loop.call_soon_threadsafe(self.broker.event_bus.publish, update_evt)

                if is_filled and final_fill_qty > 0:
                    if final_order_id not in self.broker.processed_fallback_orders:
                        self.broker.processed_fallback_orders.add(final_order_id)
                        logger.warning(f"🚀 [兜底执行] 侦测到订单 {final_order_id} 已成交 ({df_status_str})，强制签发发票。")
                        deal_id = f"FB_FALLBACK_{final_order_id}"
                        self.broker.loop.call_soon_threadsafe(
                            self.broker._publish_fill_event,
                            final_symbol, final_fill_price, final_fill_qty, 
                            final_direction, final_order_id, deal_id, final_acc_id
                        )
                        
            except Exception as e:
                logger.error(f"❌ [兜底引擎] 解析崩溃: {e}")

        return ret_code, data

class FutuBroker(BaseComponent):
    """
    Futu 交易执行网关 (v6.6 OpenSecTrade 统一上下文重构版)
    职责：
    1. 物理层交互枢纽 (HK/US)，全量切换至 OpenSecTradeContext。
    2. 引入真实账号智能探测器，消除单表 ID 覆盖陷阱。
    3. 全量支持最大额度(Buying Power)、做空池(Short Pool)与现金流水测算。
    """
    plugin_id = "FutuBroker"

    def on_init(self) -> None:
        self.config = self.context.config.get("plugin_configs", {}).get("FutuBroker", {})
        self.host = self.config.get("host", "127.0.0.1")
        self.port = self.config.get("port", 11111)
        self.markets = self.config.get("markets", ["HK", "US"]) 
        self.acc_id = self.config.get("acc_id", 0)
        self.trd_env = TrdEnv.SIMULATE if self.config.get("trd_env") == "SIMULATE" else TrdEnv.REAL
        self.unlock_pwd = os.getenv("FUTU_UNLOCK_PWD", "")
        
        # 🌟 获取券商标识，默认 FUTUSECURITIES (富途香港/国际)
        firm_str = self.config.get("security_firm", "FUTUSECURITIES").upper()
        self.security_firm = getattr(SecurityFirm, firm_str, SecurityFirm.FUTUSECURITIES)
        
        self.trd_ctxs: Dict[str, Any] = {} 
        self.local_to_broker = {}
        self.broker_to_local = {}
        self.processed_fallback_orders = set()
        self.loop = None 
        
        self._timers: List[asyncio.TimerHandle] = []
        self._resolved_acc_ids: Dict[int, int] = {} # 🌟 缓存内存对象的物理 ID，防高频查询被风控

    async def startup(self) -> None:
        self.loop = asyncio.get_running_loop()
        
        # 1. 立即订阅所有事件，确保在连接建立前不会丢失任何交易意图
        self.event_bus.subscribe(OrderEvent, self._handle_order_event)
        self.event_bus.subscribe(EODSyncRequestEvent, self.on_eod_sync)
        self.event_bus.subscribe(CashFlowSyncRequestEvent, self.on_cashflow_sync_request)
        self.event_bus.subscribe(TradingLimitQueryRequestEvent, self.on_trading_limit_query)
        self.event_bus.subscribe(MarginRatioSyncRequestEvent, self.on_margin_ratio_query)
        self.event_bus.subscribe(CancelOrderEvent, self._handle_cancel_order)
        
        # 2. 将耗时的网络连接和初始化操作放入后台任务，让 startup() 瞬间返回
        asyncio.create_task(self._background_connect_and_sync())
        
        logger.info("🟢 富途券商通道已启动，正在后台异步建立物理连接...")

    async def _background_connect_and_sync(self):
        """
        后台执行的连接与同步任务，不阻塞主启动流程。
        """
        try:
            # 🌟 为阻塞的物理连接操作增加 15 秒超时熔断
            await asyncio.wait_for(
                asyncio.to_thread(self._init_futu_contexts),
                timeout=15.0
            )
            
            self.order_signal_map = {} 
            logger.info("✅ 富途多市场券商通道物理连接就绪！")
            
            # 启动后延迟同步
            await self._initial_sync_delay()
            
        except asyncio.TimeoutError:
            logger.error("❌ [FutuBroker 启动熔断] 连接 FutuOpenD 超时 (15s)，请检查 OpenD 是否已启动或网络通畅。")
        except Exception as e:
            logger.error(f"❌ 富途后台连接与同步失败: {e}", exc_info=True)
    
    async def shutdown(self):
        for h in self._timers:
            h.cancel()
        self._timers.clear()
        
        self.event_bus.unsubscribe(OrderEvent, self._handle_order_event)
        self.event_bus.unsubscribe(EODSyncRequestEvent, self.on_eod_sync)
        self.event_bus.unsubscribe(CashFlowSyncRequestEvent, self.on_cashflow_sync_request)
        self.event_bus.unsubscribe(TradingLimitQueryRequestEvent, self.on_trading_limit_query)
        self.event_bus.unsubscribe(MarginRatioSyncRequestEvent, self.on_margin_ratio_query)
        self.event_bus.unsubscribe(CancelOrderEvent, self._handle_cancel_order)
        
        for market, ctx in self.trd_ctxs.items():
            try:
                ctx.close()
                logger.info(f"🛑 Futu [{market}] 通道已关闭")
            except: pass
    
    async def _initial_sync_delay(self):
        """[启动对账] 避开连接瞬间的 CPU/网络高峰"""
        await asyncio.sleep(2.5)
        try:
            logger.info("🚀 [冷启动] 正在执行首次全量资金、持仓与风控池同步...")
            self._sync_account_and_positions("ALL")
            self._sync_active_orders()
            # 🌟 核心升级：启动时自动提取当天日期并同步现金流，防范系统离线时错失出入金或派息
            today_str = datetime.fromtimestamp(self.context.now_ts).strftime('%Y-%m-%d')
            self._sync_cash_flow("ALL", today_str)
        except Exception as e:
            # 🚨 致命修复：绝对不能吞噬异常！必须把红色警报打出来！
            logger.error(f"❌ 冷启动资金/持仓同步发生致命崩溃: {e}", exc_info=True)
        

    def _init_futu_contexts(self):
        logger.info(f"🔗 正在建立 FutuOpenD 物理连接 [{self.host}:{self.port}] | 模式: {self.trd_env} | 券商: {self.security_firm}")
        
        # 🌟 核心升级：全线采用 OpenSecTradeContext 替换旧版的 OpenHKTradeContext 和 OpenUSTradeContext
        if "HK" in self.markets:
            hk_ctx = OpenSecTradeContext(filter_trdmarket=TrdMarket.HK, host=self.host, port=self.port, security_firm=self.security_firm)
            hk_ctx.set_handler(FutuDealHandler(self))
            hk_ctx.set_handler(OrderUpdateHandler(self))
            self._unlock_ctx(hk_ctx, "HK")
            self.trd_ctxs["HK"] = hk_ctx
            
        if "US" in self.markets:
            us_ctx = OpenSecTradeContext(filter_trdmarket=TrdMarket.US, host=self.host, port=self.port, security_firm=self.security_firm)
            us_ctx.set_handler(FutuDealHandler(self))
            us_ctx.set_handler(OrderUpdateHandler(self))
            self._unlock_ctx(us_ctx, "US")
            self.trd_ctxs["US"] = us_ctx

    def _safe_query(self, func: Callable, *args, **kwargs) -> Tuple[int, Any]:
        """[物理隔离层] 标准化所有物理接口调用"""
        func_name = getattr(func, '__name__', 'UnknownFunc')
        try:
            res = func(*args, **kwargs)
            if isinstance(res, tuple) and len(res) == 2: return res
            if "MagicMock" in str(res): return RET_ERROR, pd.DataFrame()
            return RET_ERROR, None
        except Exception as e:
            logger.error(f"💥 物理接口崩溃 [{func_name}]: {e}")
            return RET_ERROR, str(e)

    def _safe_publish(self, event: BaseEvent):
        """🌟 高度防弹的跨线程总线穿透发射器"""
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.event_bus.publish, event)
        else:
            self.event_bus.publish(event)

    def _unlock_ctx(self, ctx, market_name):
        if self.trd_env == TrdEnv.REAL:
            pwd = self.config.get("trade_password_md5", "")
            if pwd:
                ret, data = ctx.unlock_trade(is_unlock=True, password_md5=pwd)
                if ret == RET_OK: logger.info(f"🔓 [{market_name}] 解锁成功")
                else: logger.error(f"⛔ [{market_name}] 解锁失败: {data}")
        else:
            logger.info(f"🔓 [{market_name}] 模拟盘免锁")
            
    def _get_market_acc_ids(self, ctx, market_name: str) -> List[int]:
        """🌟 审计专用：获取特定市场下所有符合条件的物理账户 ID 列表"""
        import futu
        ret, data = self._safe_query(ctx.get_acc_list)
        if ret == futu.RET_OK and not data.empty:
            # 🌟 核心修复 1：适配最新 SDK，trd_env 可能是字符串 'SIMULATE' 或是整数 '1'
            env_target = "SIMULATE" if self.trd_env == futu.TrdEnv.SIMULATE else "REAL"
            env_num = "1" if self.trd_env == futu.TrdEnv.SIMULATE else "0"
            
            env_mask = data['trd_env'].astype(str).str.upper().isin([env_target, env_num])
            env_df = data[env_mask]
            
            if not env_df.empty:
                valid_df = env_df
                
                # 🌟 核心修复 2：过滤出股票账户，适配 SDK 字符串 'STOCK' 或是整数 '1'
                if self.trd_env == futu.TrdEnv.SIMULATE:
                    if 'sim_acc_type' in valid_df.columns:
                        stock_mask = valid_df['sim_acc_type'].astype(str).str.upper().isin(['1', 'STOCK'])
                        stock_sim_df = valid_df[stock_mask]
                        if not stock_sim_df.empty:
                            valid_df = stock_sim_df
                
                # 🌟 核心修复 3：适配最新 SDK 市场权限字段名的变动 (trdmarket_auth vs trdmarket_authlist)
                market_filter = "HK" if market_name == "HK" else "US"
                auth_col = 'trdmarket_auth' if 'trdmarket_auth' in valid_df.columns else 'trdmarket_authlist'
                
                if auth_col in valid_df.columns:
                    mask = valid_df[auth_col].astype(str).str.upper().str.contains(market_filter, na=False)
                    market_df = valid_df[mask]
                    if not market_df.empty:
                        return market_df['acc_id'].astype(int).tolist()
                
                # 如果匹配不到，退回所有过滤好的股票账户
                return valid_df['acc_id'].astype(int).tolist()
                    
        return [self.acc_id] if self.acc_id != 0 else []

    def _get_real_acc_id(self, ctx, market_name: str) -> int:
        """🌟 真实账户探测器：强行索要当前市场的独立底层牛牛号"""
        ctx_id = id(ctx)
        if ctx_id in self._resolved_acc_ids:
            return self._resolved_acc_ids[ctx_id]
            
        if self.acc_id != 0:
            return self.acc_id
            
        import futu
        ret, data = self._safe_query(ctx.get_acc_list)
        if ret == futu.RET_OK and not data.empty:
            env_filter = 1 if self.trd_env == futu.TrdEnv.SIMULATE else 0
            env_df = data[data['trd_env'] == env_filter]
            
            if not env_df.empty:
                valid_df = env_df
                
                # 🌟 核心终极防线：在模拟盘环境，绝对优先筛选股票账户 (sim_acc_type == 1)！
                # 阻止其错误抓取到期权(2)或期货(3)账户，杜绝 Nonexisting acc_id 惨剧
                if self.trd_env == futu.TrdEnv.SIMULATE:
                    stock_sim_df = valid_df[valid_df['sim_acc_type'] == 1]
                    if not stock_sim_df.empty:
                        valid_df = stock_sim_df
                    logger.debug(f"🔍 模拟盘账户筛选: 从 {len(env_df)} 个账户中筛选出 {valid_df['sim_acc_type']} 个股票账户")
                    logger.debug(f"🔍 模拟盘账户筛选: 从 {len(env_df)} 个账户中筛选出 {len(stock_sim_df)} 个股票账户")
                
                # 如果仍有多个匹配 (比如实盘或环境未过滤干净)，尝试按市场权限再缩小范围
                if len(valid_df) > 1:
                    market_filter = "HK" if market_name == "HK" else "US"
                    market_enum = str(futu.TrdMarket.HK if market_name == "HK" else futu.TrdMarket.US)
                    
                    # 容错匹配：尝试提取文本中的 'HK' 抑或枚举值
                    mask = valid_df['trdmarket_authlist'].astype(str).str.contains(market_filter, na=False) | \
                           valid_df['trdmarket_authlist'].astype(str).str.contains(market_enum, na=False)
                    
                    market_df = valid_df[mask]
                    if not market_df.empty:
                        valid_df = market_df

                # 最终一锤定音
                real_id = int(valid_df.iloc[0]['acc_id'])
                self._resolved_acc_ids[ctx_id] = real_id
                return real_id
            
        return self.acc_id

    def _get_all_valid_acc_ids(self, ctx) -> List[int]:
        """🌟 审计专用：获取当前交易环境下所有的有效物理账户 ID 列表"""
        import futu
        ret, data = self._safe_query(ctx.get_acc_list)
        if ret == futu.RET_OK and not data.empty:
            env_filter = 1 if self.trd_env == futu.TrdEnv.SIMULATE else 0
            env_df = data[data['trd_env'] == env_filter]
            if not env_df.empty:
                # 返回所有符合当前实盘/模拟盘环境的账号 (含股票、期权等)
                return env_df['acc_id'].astype(int).tolist()
        return [self.acc_id] if self.acc_id != 0 else []

    # ==========================================
    # 🏦 发单与底层路由操作 (Trading Actions)
    # ==========================================
    async def _handle_order_event(self, event: OrderEvent):
        # 🌟 让出道路：SOR 订单交给智能路由引擎处理，券商网关在此处放行
        if getattr(event, 'algo_name', 'NONE').upper() == "SOR":
            return
        if not self.trd_ctxs: return
        await asyncio.to_thread(self._place_futu_order, event)

    def _place_futu_order(self, event: OrderEvent):
        symbol = event.symbol
        price = event.price
        qty = event.quantity
        
        if symbol.startswith("US."): market_key = "US"
        elif symbol.startswith("HK."): 
            market_key = "HK"
            price = align_hk_tick_size(price)
        else:
            logger.error(f"❌ 无法识别市场: {symbol}")
            return

        ctx = self.trd_ctxs.get(market_key)
        if not ctx: return

        order_type_str = getattr(event, 'order_type', 'MARKET')
        futu_order_type = OrderType.NORMAL
        if order_type_str == "STOP": futu_order_type = OrderType.ABSOLUTE_LIMIT
        
        futu_side = TrdSide.BUY if event.action == ActionType.BUY else TrdSide.SELL
        
        current_acc_id = self._get_real_acc_id(ctx, market_key)
        
        ret, data = self._safe_query(
            ctx.place_order, 
            price=round(float(price), 2), 
            qty=qty, 
            code=symbol, 
            trd_side=futu_side,
            order_type=futu_order_type,
            trd_env=self.trd_env, 
            acc_id=current_acc_id
        )
        
        if ret == RET_OK and not data.empty:
            futu_order_id = str(data.iloc[0]['order_id'])
            self.local_to_broker[event.event_id] = futu_order_id
            self.broker_to_local[futu_order_id] = event.event_id
            # 👇 🌟 核心补丁：在此处建立物理单号与 AI 信号的血缘映射！
            if hasattr(event, 'signal_id') and event.signal_id:
                self.order_signal_map[futu_order_id] = event.signal_id
                logger.debug(f"🔗 [血缘绑定] 意向信号 {event.signal_id} -> 物理单号 {futu_order_id}")
                
            logger.info(f"✅ {market_key} 发单成功: {event.event_id} -> {futu_order_id}")
        else:
            logger.error(f"❌ {market_key} 发单失败: {data}")
            update_evt = OrderUpdateEvent(
                timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                account_id=str(current_acc_id), order_id=event.event_id if event.event_id is not None else "", symbol=symbol,
                action=event.action, state=OrderState.REJECTED, filled_quantity=0,
                total_quantity=qty, order_price=price, message=str(data)
            )
            self._safe_publish(update_evt)
            
    async def _handle_cancel_order(self, event: CancelOrderEvent):
        """物理撤单动作"""
        try:
            ctx = self.trd_ctxs.get(event.market)
            if ctx:
                # 🌟 核心修复 2：查表映射，将本地 SOR 单号转换为富途底层物理单号
                real_broker_id = self.local_to_broker.get(event.order_id, event.order_id)
                
                logger.debug(f"🛑 准备撤单 | 原始单号: {event.order_id} -> 物理单号: {real_broker_id}")
                
                ret, data = await asyncio.to_thread(
                    ctx.modify_order,
                    ModifyOrderOp.CANCEL,
                    real_broker_id,  # 👈 必须传入转换后的物理单号
                    0, 0.0,  # 🌟 修复 1：富途 SDK 强制要求传入 qty 和 price 的占位符
                    trd_env=self.trd_env
                )
                if ret != RET_OK:
                    logger.warning(f"⚠️ 撤销订单 {event.order_id} 失败: {data}")
                else:
                    logger.info(f"🛑 成功撤销过期的 Maker 订单: {event.order_id}")
        except Exception as e:
            logger.error(f"撤单执行异常: {e}")

    def _publish_fill_event(self, symbol, fill_price, fill_qty, direction, futu_order_id, deal_id, acc_id):
        action_enum = ActionType.BUY if direction == 'BUY' else ActionType.SELL
        local_id = self.broker_to_local.get(futu_order_id, futu_order_id)
        # 👇 🌟 核心补丁：找回最初的 AI 决策 ID (signal_id)
        original_signal_id = self.order_signal_map.get(str(futu_order_id), "")
        
        fill_evt = FillEvent(
            timestamp=self.context.now_ts, source_plugin=self.plugin_id,
            symbol=symbol, action=action_enum, filled_quantity=fill_qty,
            filled_price=fill_price, order_id=local_id, account_id=acc_id,
            signal_id=original_signal_id  # 🌟 成功把血缘带回总线！
        )
        fill_evt.commission = fill_price * fill_qty * 0.0015
        
        self.event_bus.publish(fill_evt)
        logger.info(f"💰 [全球通道成交] {acc_id} | {action_enum.name} {symbol} | {fill_qty}股 @ ${fill_price:.3f}")

    # ==========================================
    # 🏦 V6.5 对账与审计全量网络 (Audit & Sync)
    # ==========================================
    def _sync_account_and_positions(self, target_market="ALL"):
        """
        🌟 核心架构升级：按市场网关分别获取所属 Account ID，彻底隔离查询防止跨界报错。
        """
        import futu
        logger.info(f"🔄 [对账引擎] 启动全域多账户同步 (目标: {target_market})...")
        
        if not self.trd_ctxs: 
            return

        all_valid_acc_ids = set()
        market_specific_ids = {}
        
        for market, ctx in self.trd_ctxs.items():
            if target_market != "ALL" and market != target_market: 
                continue
                
            # 🌟 针对当前上下文的市场 (HK/US)，提取合法账户
            market_acc_ids = self._get_market_acc_ids(ctx, market)
            if market_acc_ids:
                logger.info(f"🔍 [{market}] 发现 {len(market_acc_ids)} 个有效账户 ID: {market_acc_ids}")
                market_specific_ids[market] = market_acc_ids
                all_valid_acc_ids.update(market_acc_ids)

        # 🚨 核心架构升级：合并所有市场的有效账户后，一次性广播最终的存活名单！
        if all_valid_acc_ids:
            self._safe_publish(ValidAccountsSyncEvent(
                valid_account_ids=list(all_valid_acc_ids),
                broker_name=self.plugin_id
            ))

        for market, acc_ids in market_specific_ids.items():
            ctx = self.trd_ctxs[market]
            for current_acc_id in acc_ids:
                # --- 1. 同步资金 (Account Info) ---
                try:
                    ret, data = self._safe_query(ctx.accinfo_query, trd_env=self.trd_env, acc_id=current_acc_id)
                    if ret == futu.RET_OK and not data.empty:
                        row = data.iloc[0]
                        final_acc_id = str(row.get('acc_id', current_acc_id))
                        
                        raw_currency = str(row.get('currency', 'N/A'))
                        if "N/A" not in raw_currency:
                            currency = raw_currency
                        elif market == "HK":
                            currency = "HKD"
                        else:
                            currency = "USD"

                        account_snapshot = {
                            "account_id": final_acc_id,
                            "broker_name": "Futu",
                            "market": target_market if target_market != "ALL" else "ALL",
                            "env": self.trd_env,
                            "total_assets": safe_float(row.get('total_assets')),
                            "cash": safe_float(row.get('cash')),
                            "buying_power": safe_float(row.get('power')),
                            "frozen_cash": safe_float(row.get('frozen_cash')),
                            "positions_val": safe_float(row.get('market_val')),
                            "unrealized_pl": safe_float(row.get('unrealized_pl')),
                            "currency": currency
                        }
                        
                        acc_evt = AccountSyncEvent(
                            timestamp=self.context.now_ts, source_plugin=self.plugin_id, account_data=account_snapshot
                        )
                        self._safe_publish(acc_evt)
                        logger.debug(f"💰 [数据采集] 账户 {final_acc_id} 资金分片同步完成。")
                    elif ret != futu.RET_OK and "Nonexisting" not in str(data):
                        logger.error(f"❌ [账户 {current_acc_id}] 资金拉取失败: {data}")
                except Exception as e:
                    logger.error(f"💥 [账户 {current_acc_id}] 资金同步环节崩溃: {e}")

                # --- 2. 同步持仓 (Positions) ---
                try:
                    aggregated_positions = []
                    ret_pos, data_pos = self._safe_query(ctx.position_list_query, trd_env=self.trd_env, acc_id=current_acc_id)
                    if ret_pos == futu.RET_OK:
                        if not data_pos.empty:
                            for _, prow in data_pos.iterrows():
                                qty = int(safe_float(prow.get('qty')))
                                if qty <= 0: continue
                                    
                                pos_item = {
                                    "symbol": str(prow.get('code', '')),
                                    "qty": qty,
                                    "can_sell_qty": int(safe_float(prow.get('can_sell_qty'))),
                                    "avg_cost": safe_float(prow.get('cost_price')),
                                    "market_val": safe_float(prow.get('market_val')),
                                    "unrealized_pl": safe_float(prow.get('pl_val'))
                                }
                                aggregated_positions.append(pos_item)
                                
                        pos_evt = PositionSyncEvent(
                            timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                            account_id=str(current_acc_id), positions=aggregated_positions
                        )
                        self._safe_publish(pos_evt)
                        logger.debug(f"🎯 [数据采集] 账户 {current_acc_id} 持仓分片同步完成。")
                    elif ret_pos != futu.RET_OK and "Nonexisting" not in str(data_pos):
                        logger.error(f"❌ [账户 {current_acc_id}] 持仓拉取失败: {data_pos}")
                except Exception as e:
                    logger.error(f"💥 [账户 {current_acc_id}] 持仓同步环节崩溃: {e}")

        logger.info(f"✅ [对账完成] 全域多账户同步结束。")

    def _sync_cash_flow(self, target_market: str, clearing_date: str):
        """💸 抓取物理级现金流凭证 (出入金/利息/交收)"""
        logger.info(f"💸 [对账引擎] 启动全账户现金流水同步 (日期: {clearing_date})...")
        
        if not self.trd_ctxs: return
        
        for market, ctx in self.trd_ctxs.items():
            if target_market != "ALL" and market != target_market: continue
            
            market_acc_ids = self._get_market_acc_ids(ctx, market)
            for current_acc_id in market_acc_ids:
                try:
                    # 🌟 核心修复：补齐 cashflow_direction=CashFlowDirection.NONE 规范请求参数
                    ret, data = self._safe_query(
                        ctx.get_acc_cash_flow, 
                        clearing_date=clearing_date, 
                        trd_env=self.trd_env, 
                        acc_id=current_acc_id,
                        cashflow_direction=CashFlowDirection.NONE
                    )
                    if ret == futu.RET_OK and not data.empty:
                        cashflows = []
                        for _, row in data.iterrows():
                            cashflows.append({
                                "cashflow_id": str(row.get('cashflow_id', '')),
                                "acc_id": str(current_acc_id),
                                "clearing_date": str(row.get('clearing_date', '')),
                                "settlement_date": str(row.get('settlement_date', '')),
                                "currency": str(row.get('currency', 'USD')),
                                "cashflow_type": str(row.get('cashflow_type', '')),
                                "cashflow_direction": str(row.get('cashflow_direction', '')),
                                "cashflow_amount": safe_float(row.get('cashflow_amount')),
                                "cashflow_remark": str(row.get('cashflow_remark', ''))
                            })
                        evt = CashFlowSyncEvent(
                            timestamp=self.context.now_ts, source_plugin=self.plugin_id, 
                            account_id=str(current_acc_id), cashflows=cashflows
                        )
                        self._safe_publish(evt)
                        logger.info(f"✅ [对账完成] 账户 {current_acc_id} 现金流水已同步 ({len(cashflows)} 条)。")
                    elif ret != futu.RET_OK:
                        # 🌟 核心修复：针对模拟盘降级日志警告等级，消除伪异常红字刷屏
                        err_str = str(data)
                        if "Paper trading does not support" in err_str:
                            logger.debug(f"ℹ️ [账户 {current_acc_id}] 模拟盘跳过现金流水拉取。")
                        elif "Nonexisting" not in err_str:
                            logger.error(f"❌ [账户 {current_acc_id}] 现金流水拉取失败: {err_str}")
                except Exception as e:
                    logger.error(f"💥 [账户 {current_acc_id}] 现金流水同步环节崩溃: {e}")

    def _query_trading_limits(self, symbol: str, price: float):
        """🛡️ 抓取极限物理购买力 (带杠杆多空极限)"""
        market = "US" if symbol.startswith("US.") else "HK"
        ctx = self.trd_ctxs.get(market)
        if not ctx: return
            
        current_acc_id = self._get_real_acc_id(ctx, market)
        try:
            ret, data = self._safe_query(
                ctx.acctradinginfo_query, order_type=futu.OrderType.NORMAL, code=symbol, 
                price=price, trd_env=self.trd_env, acc_id=current_acc_id
            )
            if ret == futu.RET_OK and not data.empty:
                row = data.iloc[0]
                limits = [{
                    "symbol": symbol,
                    "price_ref": price,
                    "max_cash_buy": safe_float(row.get('max_cash_buy')),
                    "max_margin_buy": safe_float(row.get('max_cash_and_margin_buy')), 
                    "max_position_sell": safe_float(row.get('max_position_sell')),
                    "max_sell_short": safe_float(row.get('max_sell_short')),
                    "long_required_im": safe_float(row.get('long_required_im'))
                }]
                evt = TradingLimitSyncEvent(
                    timestamp=self.context.now_ts, source_plugin=self.plugin_id, 
                    account_id=str(current_acc_id), limits=limits
                )
                self._safe_publish(evt)
                logger.debug(f"📊 [风控基建] {symbol} 极值测算完成 (带杠杆可买: {limits[0]['max_margin_buy']} 股)。")
            else:
                logger.error(f"❌ [{market}] 交易额度测算失败 ({symbol}): {data}")
        except Exception as e:
            logger.error(f"💥 [{market}] 交易额度测算崩溃 ({symbol}): {e}")

    def _sync_margin_ratios(self, symbols: List[str]):
        """📊 抓取全局做空池子与利息 (调用 TradeContext)"""
        if not symbols: return
        logger.info(f"📊 [风控基建] 启动标的融资融券参数同步 (共 {len(symbols)} 个标的)...")
        
        rates = []
        for market, ctx in self.trd_ctxs.items():
            market_symbols = [s for s in symbols if (s.startswith("US.") and market == "US") or (s.startswith("HK.") and market == "HK")]
            if not market_symbols: 
                continue
                
            try:
                # 🌟 核心修复：get_margin_ratio 属于交易上下文 (TradeContext)，不需要行情上下文
                # 富途接口入参要求为 code_list
                ret, data = self._safe_query(ctx.get_margin_ratio, code_list=market_symbols)
                if ret == futu.RET_OK and not data.empty:
                    for _, row in data.iterrows():
                        rates.append({
                            "symbol": str(row.get('code')),
                            "is_long_permit": bool(row.get('is_long_permit', True)),
                            "is_short_permit": bool(row.get('is_short_permit', False)),
                            "short_pool_remain": safe_float(row.get('short_pool_remain')),
                            "short_fee_rate": safe_float(row.get('short_fee_rate')),
                            "im_long_ratio": safe_float(row.get('im_long_ratio', 1.0)),
                            "im_short_ratio": safe_float(row.get('im_short_ratio', 1.0)),
                            "mm_long_ratio": safe_float(row.get('mm_long_ratio', 1.0))
                        })
                else:
                    logger.error(f"❌ [{market}] 融资融券参数查询失败: {data}")
            except Exception as e:
                logger.error(f"💥 [{market}] 融资融券参数查询崩溃: {e}")

        if rates:
            evt = MarginRatioSyncEvent(timestamp=self.context.now_ts, source_plugin=self.plugin_id, rates=rates)
            self._safe_publish(evt)
            logger.info(f"✅ [风控基建] 融资融券参数已更新 ({len(rates)} 个标的)。")

    def _sync_active_orders(self):
        active_statuses = [OrderStatus.SUBMITTED, OrderStatus.FILLED_PART]
        if not self.trd_ctxs: return
        
        for market, ctx in self.trd_ctxs.items():
            market_acc_ids = self._get_market_acc_ids(ctx, market)
            for current_acc_id in market_acc_ids:
                self._safe_query(ctx.order_list_query, trd_env=self.trd_env, acc_id=current_acc_id, status_filter_list=active_statuses)

    # ==========================================
    # 🔗 桥接 EventBus (Async Handlers)
    # ==========================================
    async def on_eod_sync(self, event: EODSyncRequestEvent):
        await asyncio.to_thread(self._sync_account_and_positions, event.market)

    async def on_cashflow_sync_request(self, event: CashFlowSyncRequestEvent):
        await asyncio.to_thread(self._sync_cash_flow, event.market, event.clearing_date)

    async def on_trading_limit_query(self, event: TradingLimitQueryRequestEvent):
        await asyncio.to_thread(self._query_trading_limits, event.symbol, event.price)

    async def on_margin_ratio_query(self, event: MarginRatioSyncRequestEvent):
        await asyncio.to_thread(self._sync_margin_ratios, event.symbols)
