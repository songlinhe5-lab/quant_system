# src/plugins/brokers/futu_broker.py
import os
import logging
import asyncio
import time
from typing import Optional, Dict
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
    TrdMarket
)
import pandas as pd

from src.core.component import BaseComponent
from src.core.models import AccountSyncEvent, ActionType, ActiveOrdersSyncEvent, OrderEvent, FillEvent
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
        
        if hasattr(self.broker, 'loop') and not self.broker.loop.is_closed():
            self.broker.loop.call_soon_threadsafe(
                self.broker._publish_fill_event,
                symbol, fill_price, fill_qty, direction, order_id, deal_id
            )

class OrderUpdateHandler(TradeOrderHandlerBase):
    def __init__(self, broker_instance):
        super().__init__()
        self.broker = broker_instance

    def on_recv_rsp(self, rsp_pb):
        ret_code, content = super().on_recv_rsp(rsp_pb)
        if ret_code == RET_OK:
            self.broker.loop.call_soon_threadsafe(
                self.broker._process_futu_order_update, content
            )
        return RET_OK, content

class FutuBroker(BaseComponent):
    def on_init(self) -> None:
        self.config = self.context.config.get("plugin_configs", {}).get("FutuBroker", {})
        self.host = self.config.get("host", "127.0.0.1")
        self.port = self.config.get("port", 11111)
        # ⚠️ 支持配置多个市场，默认启用 HK 和 US
        self.markets = self.config.get("markets", ["HK", "US"]) 
        self.acc_id = self.config.get("acc_id", 0)
        
        env_str = self.config.get("trd_env", "SIMULATE").upper()
        self.trd_env = TrdEnv.REAL if env_str == "REAL" else TrdEnv.SIMULATE
        self.unlock_pwd = os.getenv("FUTU_UNLOCK_PWD", "")
        
        # 🌟 核心改造：双核字典，同时存储港股和美股上下文
        self.trd_ctxs = {} 
        
        self.lot_sizes = {} 
        self.local_to_broker = {}
        self.broker_to_local = {}
        self.loop = asyncio.get_event_loop()

    async def startup(self) -> None:
        logger.info(f"🔗 正在连接富途 FutuOpenD [{self.host}:{self.port}] | 模式: {self.trd_env} | 市场: {self.markets}")
        self.loop = asyncio.get_running_loop()
        
        try:
            # 🌟 后台初始化所有市场通道
            await asyncio.to_thread(self._init_futu_contexts)
            
            self.event_bus.subscribe(OrderEvent, self._handle_order_event)
            
            if not self.trd_ctxs:
                raise ValueError("❌ 获取交易上下文失败，未能挂载任何市场通道")
            
            logger.info("🟢 富途券商通道已打通！成交监听器已挂载...")
            self._sync_account_and_positions()
            self._sync_active_orders()
        except Exception as e:
            logger.error(f"❌ 富途连接失败: {e}", exc_info=True)
            raise

    def _init_futu_contexts(self):
        """🌟 核心修复：同步方法，根据配置同时挂载港股和美股双核"""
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
        """内部方法：解锁指定的交易上下文"""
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
        
        logger.info(f"📤 收到发单请求: {event.action} {event.symbol} | 量: {event.quantity}")
        futu_side = TrdSide.BUY if event.action == ActionType.BUY else TrdSide.SELL
        
        await asyncio.to_thread(
            self._place_futu_order,
            event.event_id if event.event_id is not None else "", 
            event.symbol, 
            event.price, 
            event.quantity, 
            futu_side
        )

    def _place_futu_order(self, local_order_id: str, symbol: str, price: float, qty: int, side: str):
        """🌟 核心路由：根据前缀，发送到正确的上下文"""
        futu_symbol = symbol

        # 智能分流
        if symbol.startswith("US."):
            market_key = "US"
        elif symbol.startswith("HK."):
            market_key = "HK"
            price = align_hk_tick_size(price) # 港股需要特殊对齐
        else:
            logger.error(f"❌ 发单失败: 无法识别市场前缀 {symbol}")
            return

        ctx = self.trd_ctxs.get(market_key)
        if ctx is None:
            logger.error(f"❌ 发单失败: 未挂载 {market_key} 交易通道")
            return
        
        aligned_price = round(float(price), 2)
        
        ret, data = ctx.place_order(
            price=aligned_price,
            qty=qty,
            code=futu_symbol,
            trd_side=side,
            order_type=OrderType.NORMAL,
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

    def _sync_account_and_positions(self):
        """🌟 全账户 X光扫描：遍历当前环境下的所有子账户并聚合 (修复币种 N/A 与持仓透视)"""
        if not self.trd_ctxs: return

        logger.info(f"🔄 [账本同步] 正在启动全维度 X光扫描 (环境: {self.trd_env})...")
        
        # 1. 设立多币种资金桶
        wallet = {"HKD": {"cash": 0.0, "assets": 0.0}, "USD": {"cash": 0.0, "assets": 0.0}}
        merged_positions = {}
        
        # 固化参考汇率（本位币 USD）
        USD_TO_HKD_RATE = 7.82  
        processed_acc_ids = set()
        
        for market, ctx in self.trd_ctxs.items():
            # 获取账户列表
            ret_acc_list, data_acc_list = ctx.get_acc_list()
            
            if ret_acc_list != RET_OK or data_acc_list.empty:
                logger.warning(f"⚠️ [账本同步] 无法获取 {market} 市场账户列表，降级使用默认 acc_id: {self.acc_id}")
                valid_accs = [self.acc_id]
            else:
                env_str = 'SIMULATE' if self.trd_env == TrdEnv.SIMULATE else 'REAL'
                valid_accs = data_acc_list[data_acc_list['trd_env'] == env_str]['acc_id'].tolist()

            for a_id in valid_accs:
                if a_id in processed_acc_ids: continue
                processed_acc_ids.add(a_id)
                
                # ==========================================
                # 💰 查资金 (彻底修复 N/A 幽灵币种)
                # ==========================================
                ret_acc, data_acc = ctx.accinfo_query(trd_env=self.trd_env, acc_id=a_id)
                if ret_acc == 0 and not data_acc.empty:
                    # 强行提取币种字符串
                    raw_curr = str(data_acc.iloc[0].get('currency', '')).upper()
                    
                    # 强制归类判断
                    if 'USD' in raw_curr:
                        currency = 'USD'
                    elif 'HKD' in raw_curr:
                        currency = 'HKD'
                    else:
                        # 🌟 兜底绝杀：如果富途传回 N/A 或空，根据当前连接的通道强制分配！
                        currency = 'USD' if market == 'US' else 'HKD'
                    
                    wallet[currency]["cash"] += float(data_acc.iloc[0]['cash'])
                    wallet[currency]["assets"] += float(data_acc.iloc[0]['total_assets'])
                    
                    logger.debug(f"💰 [资金并入] 市场 {market} | 账户 {a_id} -> 强制识别为 {currency} (现金: {float(data_acc.iloc[0]['cash']):.2f})")

                # ==========================================
                # 📦 查持仓 (增加单账户持仓明细播报)
                # ==========================================
                ret_pos, data_pos = ctx.position_list_query(trd_env=self.trd_env, acc_id=a_id)
                if ret_pos == 0 and not data_pos.empty:
                    account_positions = {}
                    for _, row in data_pos.iterrows():
                        symbol = row['code']
                        qty = int(row['qty'])
                        if qty > 0: 
                            merged_positions[symbol] = merged_positions.get(symbol, 0) + qty
                            account_positions[symbol] = qty
                            
                    # 🌟 只要这个账户有股票，立刻单独打印出来！
                    if account_positions:
                        logger.info(f"📦 [单账户透视] 发现账户 {a_id} ({market}) 藏有股票: {account_positions}")
                            
        # ==========================================
        # 💱 汇率折算与最终播报 (USD本位)
        # ==========================================
        total_usd_assets = wallet["USD"]["assets"] + (wallet["HKD"]["assets"] / USD_TO_HKD_RATE)
        total_usd_cash = wallet["USD"]["cash"] + (wallet["HKD"]["cash"] / USD_TO_HKD_RATE)
        
        logger.info(f"💼 [资产分列] 🇺🇸 美元通证: 现金 ${wallet['USD']['cash']:,.2f} | 资产 ${wallet['USD']['assets']:,.2f}")
        logger.info(f"💼 [资产分列] 🇭🇰 港币通证: 现金 HK${wallet['HKD']['cash']:,.2f} | 资产 HK${wallet['HKD']['assets']:,.2f}")
        logger.info(f"🌐 [统一账本] 折算总净值 (USD本位): ${total_usd_assets:,.2f}")
        
        if merged_positions:
            logger.info(f"🎯 [全维度雷达持仓总计] {merged_positions}")
        else:
            logger.info("🎯 [全维度雷达持仓总计] 当前绝对空仓。")
            
        # 🚀 推送给系统总线
        sync_event = AccountSyncEvent(
            event_id=f"SYNC_{int(time.time()*1000)}",
            source_plugin="FutuBroker",
            cash=total_usd_cash,
            market_val=total_usd_assets - total_usd_cash,
            total_assets=total_usd_assets,
            positions=merged_positions,
            hk_assets=wallet["HKD"]["assets"],
            us_assets=wallet["USD"]["assets"]
        )
        self.event_bus.publish(sync_event) # type: ignore

    def _publish_fill_event(self, symbol: str, fill_price: float, fill_qty: int, direction: str, futu_order_id: str, deal_id: str):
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
        self.event_bus.publish(fill_event)
        
        action_str = "🟢 买入" if action_enum == ActionType.BUY else "🔴 卖出"
        logger.info(f"💰 [全球通道成交] {action_str} {symbol} | 成交量: {fill_qty}股 | 成交均价: ${fill_price:.3f} | 预估费用: ${estimated_commission:.2f}")

    def _sync_active_orders(self):
        """🌟 合并所有通道的孤儿挂单"""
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