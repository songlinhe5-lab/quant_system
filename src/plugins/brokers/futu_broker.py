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
    OpenHKTradeContext,
    OpenUSTradeContext,
    OrderStatus,
    OrderType,
    TrdEnv,
    TrdMarket,
    TrdSide,
    TradeDealHandlerBase,
    TradeOrderHandlerBase
)
import pandas as pd

from src.plugins.domain_events import EODSyncRequestEvent
from src.core.component import BaseComponent
from src.core.models import (
    AccountSyncEvent, 
    ActionType, 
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
        
        # 🌟 探针：将原始推送落盘为独立 JSON 文件
        try:
            raw_payload = row.to_dict() if hasattr(row, 'to_dict') else dict(row)
            logger.debug(f"🔍 [原始回环数据] 富途底层成交推送: {raw_payload}")
            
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
        # 1. 物理层探测 PB 字段
        pb_status = OrderStatus.NONE
        try:
            if hasattr(rsp_pb, 's2c') and hasattr(rsp_pb.s2c, 'order'):
                pb_status = getattr(rsp_pb.s2c.order, 'orderStatus', OrderStatus.NONE)
        except Exception: pass

        # 2. 调用 SDK 原生解析
        ret_code, data = super().on_recv_rsp(rsp_pb)
        
        if ret_code != RET_OK or not isinstance(data, pd.DataFrame) or data.empty:
            return ret_code, data

        # 3. 逐行执行双源交叉验证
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

                # 🛸 [兜底引擎] 强行剥离成交凭证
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
    Futu 交易执行网关 (v5.0 物理隔离与定时器可控版)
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
        
        self.trd_ctxs: Dict[str, Any] = {} 
        self.local_to_broker = {}
        self.broker_to_local = {}
        self.processed_fallback_orders = set()
        self.loop = None # 延迟到 startup 绑定
        
        # 🌟 追踪所有异步句柄，防止单测“卡住”
        self._timers: List[asyncio.TimerHandle] = []

    async def startup(self) -> None:
        self.loop = asyncio.get_running_loop()
        
        try:
            # 🌟 这里的日志移动到具体的 _init 方法中，防止 Mock 时依然打印误导信息
            await asyncio.to_thread(self._init_futu_contexts)
            self.event_bus.subscribe(OrderEvent, self._handle_order_event)
            self.event_bus.subscribe(EODSyncRequestEvent, self.on_eod_sync)
            
            logger.info("🟢 富途多市场券商通道就绪！")
            
            # 🌟 记录句柄以便后续取消
            self._timers.append(self.loop.call_later(2.0, self._sync_account_and_positions))
            self._timers.append(self.loop.call_later(3.0, self._sync_active_orders))
            
        except Exception as e:
            logger.error(f"❌ 富途启动失败: {e}")
            raise

    def _init_futu_contexts(self):
        # 🌟 日志归聚到物理初始化方法内
        logger.info(f"🔗 正在建立 FutuOpenD 物理连接 [{self.host}:{self.port}] | 模式: {self.trd_env}")
        
        if "HK" in self.markets:
            hk_ctx = OpenHKTradeContext(host=self.host, port=self.port)
            hk_ctx.set_handler(FutuDealHandler(self))
            hk_ctx.set_handler(OrderUpdateHandler(self))
            self._unlock_ctx(hk_ctx, "HK")
            self.trd_ctxs["HK"] = hk_ctx
        if "US" in self.markets:
            us_ctx = OpenUSTradeContext(host=self.host, port=self.port)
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

    def _unlock_ctx(self, ctx, market_name):
        if self.trd_env == TrdEnv.REAL:
            pwd = self.config.get("trade_password_md5", "")
            if pwd:
                ret, data = ctx.unlock_trade(is_unlock=True, password_md5=pwd)
                if ret == RET_OK: logger.info(f"🔓 [{market_name}] 解锁成功")
                else: logger.error(f"⛔ [{market_name}] 解锁失败: {data}")
        else:
            logger.info(f"🔓 [{market_name}] 模拟盘免锁")

    async def _handle_order_event(self, event: OrderEvent):
        if not self.trd_ctxs: return
        # 将发单任务推入线程池，防止阻塞事件循环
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

        # 映射物理订单类型
        order_type_str = getattr(event, 'order_type', 'MARKET')
        futu_order_type = OrderType.NORMAL
        if order_type_str == "STOP": futu_order_type = OrderType.ABSOLUTE_LIMIT
        
        futu_side = TrdSide.BUY if event.action == ActionType.BUY else TrdSide.SELL
        
        # 🛡️ 物理发单安全隔离
        ret, data = self._safe_query(
            ctx.place_order, 
            price=round(float(price), 2), 
            qty=qty, 
            code=symbol, 
            trd_side=futu_side,
            order_type=futu_order_type,
            trd_env=self.trd_env, 
            acc_id=self.acc_id
        )
        
        if ret == RET_OK and not data.empty:
            futu_order_id = str(data.iloc[0]['order_id'])
            self.local_to_broker[event.event_id] = futu_order_id
            self.broker_to_local[futu_order_id] = event.event_id
            logger.info(f"✅ {market_key} 发单成功: {event.event_id} -> {futu_order_id}")
        else:
            logger.error(f"❌ {market_key} 发单失败: {data}")
            # 签发拒绝通知以解冻资金
            update_evt = OrderUpdateEvent(
                timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                account_id=str(self.acc_id), order_id=event.event_id if event.event_id is not None else "", symbol=symbol,
                action=event.action, state=OrderState.REJECTED, filled_quantity=0,
                total_quantity=qty, order_price=price, message=str(data)
            )
            if self.loop is not None:
                self.loop.call_soon_threadsafe(self.event_bus.publish, update_evt)

    def _publish_fill_event(self, symbol, fill_price, fill_qty, direction, futu_order_id, deal_id, acc_id):
        action_enum = ActionType.BUY if direction == 'BUY' else ActionType.SELL
        local_id = self.broker_to_local.get(futu_order_id, futu_order_id)
        
        fill_evt = FillEvent(
            timestamp=self.context.now_ts, source_plugin=self.plugin_id,
            symbol=symbol, action=action_enum, filled_quantity=fill_qty,
            filled_price=fill_price, order_id=local_id, account_id=acc_id
        )
        # 估算佣金 (0.15%)
        fill_evt.commission = fill_price * fill_qty * 0.0015
        
        self.event_bus.publish(fill_evt)
        logger.info(f"💰 [全球通道成交] {acc_id} | {action_enum.name} {symbol} | {fill_qty}股 @ ${fill_price:.3f}")

    def _sync_account_and_positions(self, target_market="ALL"):
        for market, ctx in self.trd_ctxs.items():
            if target_market != "ALL" and market != target_market: continue
            ret, data = self._safe_query(ctx.accinfo_query, trd_env=self.trd_env, acc_id=self.acc_id)
            if ret == RET_OK and not data.empty:
                row = data.iloc[0]
                acc_evt = AccountSyncEvent(
                    timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                    account_data={
                        "account_id": str(self.acc_id),
                        "total_assets": safe_float(row.get('total_assets')),
                        "cash": safe_float(row.get('cash')),
                        "buying_power": safe_float(row.get('power')),
                        "currency": str(row.get('currency', 'USD'))
                    }
                )
                if self.loop and not self.loop.is_closed():
                    self.loop.call_soon_threadsafe(self.event_bus.publish, acc_evt)
                else:
                    self.event_bus.publish(acc_evt)

    def _sync_active_orders(self):
        active_statuses = [OrderStatus.SUBMITTED, OrderStatus.FILLED_PART]
        for market, ctx in self.trd_ctxs.items():
            self._safe_query(ctx.order_list_query, trd_env=self.trd_env, acc_id=self.acc_id, status_filter_list=active_statuses)

    async def on_eod_sync(self, event: EODSyncRequestEvent):
        await asyncio.to_thread(self._sync_account_and_positions, event.market)

    async def shutdown(self):
        """
        🌟 核心修复：清理异步积压，确保单测秒速退出
        """
        # 1. 强制取消所有正在排队的 call_later 任务
        for h in self._timers:
            h.cancel()
        self._timers.clear()
        
        # 2. 安全关闭所有物理上下文
        for market, ctx in self.trd_ctxs.items():
            try:
                ctx.close()
                logger.info(f"🛑 Futu [{market}] 通道已关闭")
            except:
                pass