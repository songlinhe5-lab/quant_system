import json
import os
import logging
import asyncio
from dotenv import load_dotenv

# 导入 Futu SDK
from futu import (
    OpenUSTradeContext,     # 👈 美股专用上下文
    OpenHKTradeContext,     # 👈 港股专用上下文
    OrderStatus,
    TradeDealHandlerBase,   
    TrdEnv, 
    TrdSide, 
    OrderType, 
    TradeOrderHandlerBase, 
    RET_OK,
    TrdMarket,
    UpdateOrderPush
)
import pandas as pd

from src.plugins.domain_events import EODSyncRequestEvent
from src.core.component import BaseComponent
from src.core.models import AccountSyncEvent, OrderState, OrderUpdateEvent, PositionSyncEvent, ActionType, ActiveOrdersSyncEvent, OrderEvent, FillEvent
from src.core.event_bus import EventBus
from src.core.context import SystemContext

load_dotenv(override=True)
logger = logging.getLogger("FutuBroker")

def align_hk_tick_size(price: float) -> float:
    """简易版港股价位规整逻辑"""
    if price > 500: step = 0.50
    elif price > 100: step = 0.10
    elif price > 20: step = 0.05
    else: step = 0.01
    return round(round(price / step) * step, 3)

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
        
        
        # 🌟 新增探针：将 Pandas Series 转化为字典，并直接落盘为独立 JSON 文件！
        try:
            raw_payload = row.to_dict() if hasattr(row, 'to_dict') else dict(row)
            logger.debug(f"🔍 [原始回环数据] 富途底层成交推送: {raw_payload}")
            
            # 确保存储目录存在
            log_dir = os.path.join(os.getcwd(), "logs", "order")
            os.makedirs(log_dir, exist_ok=True)
            
            # 优先使用成交的 deal_id，如果没有则使用 order_id
            file_id = deal_id if deal_id else order_id
            if file_id:
                file_path = os.path.join(log_dir, f"{file_id}.json")
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(raw_payload, f, ensure_ascii=False, indent=4)
                    
        except Exception as e:
            logger.error(f"❌ 保存原始成交 JSON 失败: {e}")
        
        # 🌟 核心提取：捕获这是哪个资金账户成交的
        acc_id = str(row.get('acc_id', self.broker.acc_id))
        
        if hasattr(self.broker, 'loop') and not self.broker.loop.is_closed():
            self.broker.loop.call_soon_threadsafe(
                self.broker._publish_fill_event,
                symbol, fill_price, fill_qty, direction, order_id, deal_id, acc_id
            )

class OrderUpdateHandler(TradeOrderHandlerBase):
    """
    🌟 双擎兜底引擎 (Dual-Engine Fallback - Protobuf 扁平双核兜底版)
    防范模拟盘 Deal 通道装死。通过拍平 Protobuf，并与 DataFrame 交叉验证，实现 100% 免疫丢失。
    同时负责向总线发射 OrderUpdateEvent 以维护微观订单状态机。
    """
    def __init__(self, broker_instance):
        super().__init__()
        self.broker = broker_instance

    def _flatten_pb(self, pb_obj, flat_dict=None):
        """🌟 核心黑科技：递归遍历 Protobuf 字段，将嵌套结构彻底拍平为一维字典"""
        if flat_dict is None:
            flat_dict = {}
        try:
            # ListFields 会返回该 pb 对象中所有已赋值的 (描述符, 值)
            if hasattr(pb_obj, "ListFields"):
                for desc, val in pb_obj.ListFields():
                    if desc.type == desc.TYPE_MESSAGE:
                        # 如果是嵌套的 Message (如 header, order)，递归拍平
                        self._flatten_pb(val, flat_dict)
                    else:
                        # 直接提取其原生驼峰命名作为 Key
                        flat_dict[desc.name] = val
        except Exception:
            pass
        return flat_dict

    def on_recv_rsp(self, rsp_pb):
        
        logger.debug(f"🚀 [OrderUpdateHandler] orderStatus {rsp_pb}")
        try:
            ret_code, data = super().on_recv_rsp(rsp_pb)
            
            # 🌟 降维打击：无论 accID 是在 s2c.header 还是 s2c.order 里，统统拍扁抓出来！
            flat_pb = {}
            try:
                if hasattr(rsp_pb, 's2c'):
                    flat_pb = self._flatten_pb(rsp_pb.s2c)
                else:
                    flat_pb = self._flatten_pb(rsp_pb)
            except Exception as e:
                logger.debug(f"拍平 PB 异常: {e}")

            # 在遍历 DataFrame 时进行双源交叉兜底
            if ret_code == RET_OK and isinstance(data, pd.DataFrame) and not data.empty:
                for _, row in data.iterrows():
                    try:
                        # --- 数据准备 ---
                        pb_status = int(flat_pb.get('orderStatus', OrderStatus.NONE))
                        df_status_str = str(row.get('order_status', '')).upper()
                        is_filled = ('FILLED' in df_status_str) or (pb_status in [OrderStatus.FILLED_PART, OrderStatus.FILLED_ALL])

                        pb_fill_qty = safe_float(flat_pb.get('fillQty', 0.0))
                        df_fill_qty = safe_float(row.get('dealt_qty', 0.0))
                        final_fill_qty = pb_fill_qty if pb_fill_qty > 0 else df_fill_qty

                        pb_order_id_ex = str(flat_pb.get('orderIDEx', ''))
                        df_order_id = str(row.get('order_id', ''))
                        final_order_id = pb_order_id_ex if pb_order_id_ex else df_order_id

                        pb_acc_id = str(flat_pb.get('accID', ''))
                        df_acc_id = str(row.get('acc_id', ''))
                        final_acc_id = pb_acc_id if pb_acc_id else (df_acc_id if df_acc_id else str(self.broker.acc_id))

                        final_symbol = str(row.get('code', ''))
                        if not final_symbol:
                            pb_code = str(flat_pb.get('code', ''))
                            pb_market = int(flat_pb.get('trdMarket', 0))
                            prefix = "US." if pb_market == 2 else "HK."
                            final_symbol = f"{prefix}{pb_code}"

                        pb_fill_price = safe_float(flat_pb.get('fillAvgPrice', 0.0))
                        df_fill_price = safe_float(row.get('dealt_avg_price', 0.0))
                        final_fill_price = pb_fill_price if pb_fill_price > 0 else df_fill_price

                        pb_trd_side = str(flat_pb.get('trdSide', ''))
                        df_trd_side = str(row.get('trd_side', 'BUY')).upper()
                        if pb_trd_side == '1' or 'BUY' in df_trd_side:
                            final_direction = 'BUY'
                        else:
                            final_direction = 'SELL'

                        # ========================================================
                        # 📡 [状态机织入] 触发 OrderUpdateEvent 维护微观资金冻结池
                        # ========================================================
                        state_map = {
                            'SUBMITTED': OrderState.SUBMITTED,
                            'FILLED_PART': OrderState.PARTIAL,
                            'FILLED_ALL': OrderState.FILLED,
                            'CANCELLED_ALL': OrderState.CANCELLED,
                            'CANCELLED_PART': OrderState.CANCELLED,
                            'FAILED': OrderState.FAILED,
                            'DELETED': OrderState.CANCELLED,
                        }
                        order_state = state_map.get(df_status_str, OrderState.PENDING)
                        
                        action_enum = ActionType.BUY if final_direction == 'BUY' else ActionType.SELL
                        
                        if hasattr(self.broker, 'loop') and not self.broker.loop.is_closed():
                            update_evt = OrderUpdateEvent(
                                timestamp=self.broker.context.now_ts,
                                source_plugin=self.broker.plugin_id,
                                account_id=final_acc_id,
                                order_id=final_order_id,
                                symbol=final_symbol,
                                action=action_enum,
                                state=order_state,
                                filled_quantity=int(final_fill_qty),
                                total_quantity=int(row.get('qty', 0.0)),
                                order_price=float(row.get('price', 0.0)),
                                avg_price=final_fill_price
                            )
                            self.broker.loop.call_soon_threadsafe(self.broker.event_bus.publish, update_evt)

                        # ========================================================
                        # 🛸 [兜底引擎] 防止 Deal 通道罢工，强行剥离成交凭证
                        # ========================================================
                        if is_filled and final_fill_qty > 0:
                            if final_order_id not in self.broker.processed_fallback_orders:
                                self.broker.processed_fallback_orders.add(final_order_id)
                                logger.warning(f"🚀 [兜底引擎启动] 侦测到订单 {final_order_id} 已成交，强行提权接管 FillEvent！")

                                deal_id = f"FB_FALLBACK_{final_order_id}"

                                if hasattr(self.broker, 'loop') and not self.broker.loop.is_closed():
                                    self.broker.loop.call_soon_threadsafe(
                                        self.broker._publish_fill_event,
                                        final_symbol, final_fill_price, int(final_fill_qty), 
                                        final_direction, final_order_id, deal_id, final_acc_id
                                    )
                            
                    except Exception as e:
                        logger.error(f"❌ 兜底行解析异常: {e}", exc_info=True)      
            
            return RET_OK, data
            
        except Exception as e:
            logger.error(f"❌ 订单更新宏观处理异常: {e}", exc_info=True)
            # 出现异常仍尽量返回标准格式，不阻塞后续 SDK 内部逻辑
            return -1, None

def safe_float(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return 0.0

class FutuBroker(BaseComponent):
    def on_init(self) -> None:
        self.config = self.context.config.get("plugin_configs", {}).get("FutuBroker", {})
        self.host = self.config.get("host", "127.0.0.1")
        self.port = self.config.get("port", 11111)
        self.markets = self.config.get("markets", ["HK", "US"]) 
        self.acc_id = self.config.get("acc_id", 0) # 默认回退账户
        
        env_str = self.config.get("trd_env", "SIMULATE").upper()
        self.trd_env = TrdEnv.REAL if env_str == "REAL" else TrdEnv.SIMULATE
        self.unlock_pwd = os.getenv("FUTU_UNLOCK_PWD", "")
        
        # 🌟 双核字典，同时存储港股和美股上下文
        self.trd_ctxs = {} 
        self.local_to_broker = {}
        self.broker_to_local = {}
        self.loop = asyncio.get_event_loop()
                
        # 🌟 兜底引擎已处理订单池
        self.processed_fallback_orders = set()

    async def startup(self) -> None:
        logger.info(f"🔗 正在连接富途 FutuOpenD [{self.host}:{self.port}] | 模式: {self.trd_env} | 市场: {self.markets}")
        self.loop = asyncio.get_running_loop()
        
        try:
            # 后台初始化所有市场通道
            await asyncio.to_thread(self._init_futu_contexts)
            
            self.event_bus.subscribe(OrderEvent, self._handle_order_event)
            # 🌟 织入财务大管家的盘末对账指令监听
            self.event_bus.subscribe(EODSyncRequestEvent, self.on_eod_sync)
            
            if not self.trd_ctxs:
                raise ValueError("❌ 获取交易上下文失败，未能挂载任何市场通道")
            
            logger.info("🟢 富途多账户券商通道已打通！")
            # 延迟 2 秒执行全量快照拉取，确保事件总线其他监听器已挂载
            self.loop.call_later(2.0, self._sync_account_and_positions)
            self.loop.call_later(3.0, self._sync_active_orders)
            
        except Exception as e:
            logger.error(f"❌ 富途连接失败: {e}", exc_info=True)
            raise

    def _init_futu_contexts(self):
        if "HK" in self.markets:
            hk_ctx = OpenHKTradeContext(host=self.host, port=self.port)
            hk_ctx.set_handler(FutuDealHandler(self))
            hk_ctx.set_handler(OrderUpdateHandler(self))
            self._unlock_ctx(hk_ctx, "HK")
            self.trd_ctxs["HK"] = hk_ctx
            logger.info("🇭🇰 已挂载【港股】专属交易上下文")

        if "US" in self.markets:
            us_ctx = OpenUSTradeContext(host=self.host, port=self.port)
            us_ctx.set_handler(FutuDealHandler(self))
            us_ctx.set_handler(OrderUpdateHandler(self))
            self._unlock_ctx(us_ctx, "US")
            self.trd_ctxs["US"] = us_ctx
            logger.info("🇺🇸 已挂载【美股】专属交易上下文")

    def _unlock_ctx(self, ctx, market_name):
        if self.trd_env == TrdEnv.REAL:
            trade_pwd_md5 = self.config.get("trade_password_md5", "")
            if not trade_pwd_md5:
                logger.error(f"❌ [安全警报] 实盘模式下未配置 {market_name} 密码！")
            else:
                ret, data = ctx.unlock_trade(is_unlock=True, password_md5=trade_pwd_md5)
                if ret == RET_OK:
                    logger.info(f"🔓 [{market_name} 解锁] 实盘防线已解除")
                else:
                    logger.error(f"⛔ [{market_name} 解锁] 致命拦截: {data}")
        else:
            logger.info(f"🔓 [{market_name} 解锁] 模拟盘跳过校验")

    async def shutdown(self) -> None:
        for market, ctx in self.trd_ctxs.items():
            ctx.close()
            logger.info(f"🛑 富途【{market}】通道已安全关闭。")

    # ==========================================
    # 🎯 智能动态路由发单
    # ==========================================
    async def _handle_order_event(self, event: OrderEvent):
        if not self.trd_ctxs: return
        
        order_type = getattr(event, 'order_type', 'MARKET')
        logger.info(f"📤 收到发单请求: {event.action} {event.symbol} | 量: {event.quantity}")
        futu_side = TrdSide.BUY if event.action == ActionType.BUY else TrdSide.SELL
        
        await asyncio.to_thread(
            self._place_futu_order,
            event.event_id if event.event_id is not None else "", 
            event.symbol, 
            event.price, 
            event.quantity, 
            futu_side,
            order_type
        )

    def _place_futu_order(self, local_order_id: str, symbol: str, price: float, qty: int, side: str, order_type: str):
        futu_symbol = symbol

        if symbol.startswith("US."): market_key = "US"
        elif symbol.startswith("HK."): 
            market_key = "HK"
            price = align_hk_tick_size(price)
        else:
            logger.error(f"❌ 发单失败: 无法识别市场前缀 {symbol}")
            return

        ctx = self.trd_ctxs.get(market_key)
        if ctx is None:
            logger.error(f"❌ 发单失败: 未挂载 {market_key} 交易通道")
            return
        
        aligned_price = round(float(price), 2)
        
        # 🌟 映射物理订单类型
        futu_order_type = OrderType.NORMAL
        if order_type == "MARKET":
            # 富途部分市场无纯市价单，使用 NORMAL (限价单) 配合现价，等效于市价吃单
            futu_order_type = OrderType.NORMAL 
        elif order_type == "LIMIT":
            futu_order_type = OrderType.NORMAL
        elif order_type == "STOP":
            futu_order_type = OrderType.ABSOLUTE_LIMIT
        
        ret, data = ctx.place_order(
            price=aligned_price,
            qty=qty,
            code=futu_symbol,
            trd_side=side,
            order_type=futu_order_type,
            trd_env=self.trd_env, 
            fill_outside_rth=False,
        )
        
        if ret == RET_OK:
            if isinstance(data, pd.DataFrame) and not data.empty:
                futu_order_id = str(data.iloc[0]['order_id'])
                self.local_to_broker[local_order_id] = futu_order_id
                self.broker_to_local[futu_order_id] = local_order_id
                logger.info(f"✅ {market_key} 发单成功 | 本地单号: {local_order_id} -> 券商单号: {futu_order_id}")
        else:
            logger.error(f"❌ {market_key} 发单被拒: {data}")
            # 🌟 触发拒单通知，帮助资管网关解冻额度
            action_enum = ActionType.BUY if side == TrdSide.BUY else ActionType.SELL
            update_evt = OrderUpdateEvent(
                timestamp=self.context.now_ts, source_plugin="FutuBroker",
                account_id=str(self.acc_id), order_id=local_order_id, symbol=symbol,
                action=action_enum, state=OrderState.REJECTED, filled_quantity=0,
                total_quantity=qty, order_price=aligned_price, message=str(data)
            )
            if hasattr(self, 'loop') and not self.loop.is_closed():
                self.loop.call_soon_threadsafe(self.event_bus.publish, update_evt)
                
    # ==========================================
    # 🧹 盘末对账模块与状态同步引擎
    # ==========================================
    async def on_eod_sync(self, event: EODSyncRequestEvent):
        """响应财务总监的盘末清洗指令"""
        await asyncio.to_thread(self._sync_account_and_positions, event.market)

    # ==========================================
    # 🗄️ v2.0 状态同步引擎 (State Synchronization)
    # ==========================================
    def _sync_account_and_positions(self, target_market: str = "ALL"):
        """分离式独立账户 X 光扫描，严格遵循 v2.0 数据库架构"""
        if not self.trd_ctxs: return

        logger.info(f"🔄 [绝对账本同步] 正在向富途底层发起多账户快照拉取 (环境: {self.trd_env})...")
        processed_acc_ids = set()
        
        for market, ctx in self.trd_ctxs.items():
            if target_market != "ALL" and market != target_market: continue
            
            ret_acc_list, data_acc_list = ctx.get_acc_list()
            
            if ret_acc_list != RET_OK or data_acc_list.empty:
                logger.warning(f"⚠️ 无法获取 {market} 账户列表，降级使用配置中的 acc_id: {self.acc_id}")
                valid_accs = [self.acc_id]
            else:
                env_str = 'SIMULATE' if self.trd_env == TrdEnv.SIMULATE else 'REAL'
                valid_accs = data_acc_list[data_acc_list['trd_env'] == env_str]['acc_id'].tolist()

            for a_id in valid_accs:
                a_id = str(a_id)
                if a_id in processed_acc_ids: continue
                processed_acc_ids.add(a_id)
                
                # ==========================================
                # 💰 1. 抓取该资金账户详情
                # ==========================================
                ret_acc, data_acc = ctx.accinfo_query(trd_env=self.trd_env, acc_id=int(a_id) if a_id.isdigit() else a_id)
                if ret_acc == RET_OK and not data_acc.empty:
                    row = data_acc.iloc[0]
                    raw_curr = str(row.get('currency', '')).upper()
                    
                    # 强行纠正 N/A 币种
                    if 'USD' in raw_curr: currency = 'USD'
                    elif 'HKD' in raw_curr: currency = 'HKD'
                    else: currency = 'USD' if market == 'US' else 'HKD'

                    acc_data = {
                        "account_id": a_id,
                        "broker_name": "FUTU",
                        "market": market,
                        "env": "REAL" if self.trd_env == TrdEnv.REAL else "SIMULATE",
                        "currency": currency,
                        "total_assets": safe_float(row.get('total_assets', 0.0)),
                        "cash": safe_float(row.get('cash', 0.0)),
                        "buying_power": safe_float(row.get('power', 0.0)),
                        "frozen_cash": safe_float(row.get('frozen_cash', 0.0)),
                        "positions_val": safe_float(row.get('market_val', 0.0)),
                        "unrealized_pnl": safe_float(row.get('unrealized_pl', 0.0))
                    }
                    
                    logger.info(f"🏦 [账户锚定] {market}区 | ID: {a_id} | 净值: {currency} {acc_data['total_assets']:,.2f} | 购买力: {acc_data['buying_power']:,.2f}")
                    
                    # 发送资金池绝对真理事件
                    self.event_bus.publish(AccountSyncEvent(
                        account_data=acc_data,
                        source_plugin="FutuBroker",
                        timestamp=self.context.now_ts
                    ))

                # ==========================================
                # 📦 2. 抓取该资金账户持仓
                # ==========================================
                ret_pos, data_pos = ctx.position_list_query(trd_env=self.trd_env, acc_id=int(a_id) if a_id.isdigit() else a_id)
                positions_list = []
                
                if ret_pos == RET_OK and not data_pos.empty:
                    for _, prow in data_pos.iterrows():
                        qty = int(prow.get('qty', 0))
                        if qty > 0:
                            positions_list.append({
                                "symbol": str(prow.get('code', '')),
                                "qty": qty,
                                "can_sell_qty": int(prow.get('can_sell_qty', 0)),
                                "avg_cost": safe_float(prow.get('cost_price', 0.0)),
                                "market_val": safe_float(prow.get('market_val', 0.0)),
                                "unrealized_pnl": safe_float(prow.get('unrealized_pl', 0.0))
                            })
                            
                # 发送持仓绝对真理事件 (注意：即使 positions_list 为空，也必须发送，用于让 DataRecorder 清空数据库中已平仓的记录)
                self.event_bus.publish(PositionSyncEvent(
                    account_id=a_id,
                    positions=positions_list,
                    source_plugin="FutuBroker",
                    timestamp=self.context.now_ts
                ))
                
                if positions_list:
                    pos_summary = {p['symbol']: p['qty'] for p in positions_list}
                    logger.info(f"🎯 [持仓锚定] 账户 {a_id} 探测到真实底仓: {pos_summary}")
                else:
                    logger.info(f"🎯 [持仓锚定] 账户 {a_id} 探测到当前空仓。")

    # ==========================================
    # 🧾 成交回环与孤儿挂单
    # ==========================================
    def _publish_fill_event(self, symbol: str, fill_price: float, fill_qty: int, direction: str, futu_order_id: str, deal_id: str, acc_id: str):
        action_enum = ActionType.BUY if direction == 'BUY' else ActionType.SELL
        estimated_commission = fill_price * fill_qty * 0.0015 
        local_order_id = self.broker_to_local.get(futu_order_id, futu_order_id)
        
        fill_event = FillEvent(
            timestamp=self.context.now_ts,
            source_plugin="FutuBroker",
            symbol=symbol,
            action=action_enum,
            filled_quantity=fill_qty,
            filled_price=fill_price,
            commission=estimated_commission,
            order_id=local_order_id
        )
        # 🌟 动态挂载执行账户ID，供 DataRecorder 写入流水表
        fill_event.account_id = acc_id 
        
        self.event_bus.publish(fill_event)
        
        action_str = "🟢 买入" if action_enum == ActionType.BUY else "🔴 卖出"
        logger.info(f"💰 [全球通道成交] 账户: {acc_id} | {action_str} {symbol} | 成交量: {fill_qty}股 | 成交价: ${fill_price:.3f}")

    def _sync_active_orders(self):
        if not self.trd_ctxs: return

        active_statuses = [OrderStatus.WAITING_SUBMIT, OrderStatus.SUBMITTING, OrderStatus.SUBMITTED, OrderStatus.FILLED_PART]
        all_active_orders = []

        for market, ctx in self.trd_ctxs.items():
            ret, data = ctx.order_list_query(trd_env=self.trd_env, acc_id=self.acc_id, status_filter_list=active_statuses)
            if ret == RET_OK and isinstance(data, pd.DataFrame) and not data.empty:
                for _, row in data.iterrows():
                    all_active_orders.append({
                        "order_id": str(row.get('order_id', '')),
                        "symbol": row.get('code', ''),
                        "action": row.get('trd_side', ''),
                        "qty": int(row.get('qty', 0)),
                        "filled_qty": int(row.get('fill_qty', 0)),
                        "price": float(row.get('price', 0)),
                        "status": row.get('order_status', '')
                    })

        if not all_active_orders:
            logger.info("✨ [孤儿挂单回收] 跨市场扫描完毕，网络中无游离挂单。")
            return

        logger.warning(f"🚨 [孤儿挂单回收] 警报！捕获到 {len(all_active_orders)} 笔跨市场游离挂单！")
        sync_event = ActiveOrdersSyncEvent(
            timestamp=self.context.now_ts,
            source_plugin="FutuBroker",
            active_orders=all_active_orders
        )
        self.event_bus.publish(sync_event)