# src/plugins/brokers/futu_broker.py
import os
import logging
import asyncio
import time
from typing import Optional
from dotenv import load_dotenv

# 导入 Futu SDK
from futu import (
    OpenUSTradeContext,     # 👈 美股专用上下文
    OpenHKTradeContext,
    OrderStatus,
    TradeDealHandlerBase,     # 👈 港股专用上下文
    TrdEnv, 
    TrdSide, 
    OrderType, 
    TradeOrderHandlerBase, 
    RET_OK
)
import pandas as pd

from src.core.component import BaseComponent
from src.core.models import AccountSyncEvent, ActionType, ActiveOrdersSyncEvent, OrderEvent, FillEvent
from src.core.event_bus import EventBus
from src.core.context import SystemContext

load_dotenv(override=True)
logger = logging.getLogger("FutuBroker")

def align_hk_tick_size(price: float) -> float:
    """
    简易版港股价位规整逻辑（示例）
    """
    if price > 500:
        step = 0.50
    elif price > 100:
        step = 0.10
    elif price > 20:
        step = 0.05
    else:
        step = 0.01
    
    # 向下或四舍五入对齐到合法的 step 边界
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
            # 防御性编程：兼容 DataFrame 和 List 格式
            if isinstance(data, pd.DataFrame):
                for _, row in data.iterrows():
                    self._dispatch_fill(row)
            elif isinstance(data, list):
                for row in data:
                    self._dispatch_fill(row)
                    
        return RET_OK, data

    def _dispatch_fill(self, row):
        # 提取核心成交字段
        symbol = row['code']
        fill_price = float(row['price'])
        fill_qty = int(row['qty'])
        order_id = str(row['order_id'])
        deal_id = str(row['deal_id'])
        direction = row['trd_side']  # 通常为 'BUY' 或 'SELL'
        
        # 🌟 核心修复：跨线程安全投递！绝不能在这里直接 publish
        if hasattr(self.broker, 'loop') and not self.broker.loop.is_closed():
            self.broker.loop.call_soon_threadsafe(
                self.broker._publish_fill_event,
                symbol, fill_price, fill_qty, direction, order_id, deal_id
            )

class FutuBroker(BaseComponent):
    def on_init(self) -> None:
        self.config = self.context.config.get("plugin_configs", {}).get("FutuBroker", {})
        
        self.host = self.config.get("host", "127.0.0.1")
        self.port = self.config.get("port", 11111)
        self.market = self.config.get("market", "US")
        self.acc_id = self.config.get("acc_id", 0)
        
        # ⚠️ 强制安全校验：判断是模拟盘还是实盘
        env_str = self.config.get("trd_env", "SIMULATE").upper()
        self.trd_env = TrdEnv.REAL if env_str == "REAL" else TrdEnv.SIMULATE
        
        self.unlock_pwd = os.getenv("FUTU_UNLOCK_PWD", "")
        self.trd_ctx = None
        self.lot_sizes = {} # 内部缓存，避免频繁查询
        
        # 🌟 核心新增：双向护照映射表
        self.local_to_broker = {}  # local_event_id -> futu_order_id
        self.broker_to_local = {}  # futu_order_id -> local_event_id
        
        # 获取当前 asyncio 的事件循环，用于将富途的子线程回调推送到主异步循环
        self.loop = asyncio.get_event_loop()

    async def startup(self) -> None:
        """异步启动：将同步连接过程放入线程池，避免阻塞系统点火"""
        logger.info(f"🔗 正在连接富途 FutuOpenD [{self.host}:{self.port}] | 模式: {self.trd_env}")
        
        # 捕获主事件循环，为跨线程通信做准备
        self.loop = asyncio.get_running_loop()
        
        try:
            # 在后台线程初始化富途连接
            await asyncio.to_thread(self._init_futu_context)
            
            # 订阅内部的下单事件 (监听到 AI 发出的 OrderEvent，就执行物理发单)
            self.event_bus.subscribe(OrderEvent, self._handle_order_event)
            
            if self.trd_ctx is None:
                raise ValueError("❌ 获取交易上下文失败，请检查配置")
            
            # 🌟 新增 1：注册成交回报拦截器
            self.trd_ctx.set_handler(FutuDealHandler(self))
            
            # 🌟 修复：智能环境感知解锁
            if self.trd_env == TrdEnv.REAL:
                # 如果是实盘，必须从配置中读取真实的 MD5 密码
                trade_pwd_md5 = self.config.get("trade_password_md5", "")
                if not trade_pwd_md5:
                    logger.error("❌ [安全警报] 实盘模式下未配置 trade_password_md5，系统将无法交易！")
                else:
                    unlock_ret, unlock_data = self.trd_ctx.unlock_trade(is_unlock=True, password_md5=trade_pwd_md5)
                    if unlock_ret == RET_OK:
                        logger.info(f"🔓 [交易解锁] 实盘防线已解除 (或已处于解锁状态: {unlock_data})")
                    else:
                        logger.error(f"⛔ [交易解锁] 致命拦截: {unlock_data}")
            else:
                # 模拟盘直接跳过解锁，防止触发防暴力破解锁定
                logger.info("🔓 [交易解锁] 当前为模拟盘环境，安全协议已自动豁免，跳过密码校验。")
            
            logger.info("🟢 富途券商通道已打通！成交监听器已挂载...")
            
            # 🌟 系统启动时的第一次绝对对账！
            self._sync_account_and_positions()
            
            # 🌟 2. 孤儿挂单回收 (防资金冻结盲区)
            self._sync_active_orders()
        except Exception as e:
            logger.error(f"❌ 富途连接失败，请检查 FutuOpenD 是否启动: {e}")
            raise

    def _init_futu_context(self):
        """同步方法：初始化上下文并解锁交易"""
        # 🌟 修复：根据配置的市场，动态分配专用的交易通道
        if self.market.upper() == "US":
            self.trd_ctx = OpenUSTradeContext(host=self.host, port=self.port)
            logger.info("🇺🇸 已挂载【美股】专属交易上下文")
        elif self.market.upper() == "HK":
            self.trd_ctx = OpenHKTradeContext(host=self.host, port=self.port)
            logger.info("🇭🇰 已挂载【港股】专属交易上下文")
        else:
            raise ValueError(f"❌ 不支持的交易市场配置: {self.market}")
        
        # 注册订单状态推送回调（这是一个独立线程）
        class OrderUpdateHandler(TradeOrderHandlerBase):
            def __init__(self, broker_instance):
                super().__init__()
                self.broker = broker_instance

            def on_recv_rsp(self, rsp_pb):
                """富途底层线程的回调函数"""
                ret_code, content = super().on_recv_rsp(rsp_pb)
                if ret_code == RET_OK:
                    # 使用 threadsafe 方法，把数据安全地扔回我们 asyncio 的事件总线
                    self.broker.loop.call_soon_threadsafe(
                        self.broker._process_futu_order_update, content
                    )
                return RET_OK, content

        self.trd_ctx.set_handler(OrderUpdateHandler(self))
        
        # 解锁交易 (实盘必须解锁)
        if self.trd_env == TrdEnv.REAL:
            if not self.unlock_pwd:
                raise ValueError("实盘模式下必须在 .env 中配置 FUTU_UNLOCK_PWD！")
            ret, data = self.trd_ctx.unlock_trade(self.unlock_pwd)
            if ret != RET_OK:
                raise RuntimeError(f"交易解锁失败: {data}")
            logger.info("🔓 真实账户交易已解锁，实盘防火墙降下！")

    async def shutdown(self) -> None:
        if self.trd_ctx:
            self.trd_ctx.close()
            logger.info("🛑 富途券商通道已安全关闭。")

    # ==========================================
    # 🎯 发单链路：AI(总线) -> 转化为Futu格式 -> 发送到交易所
    # ==========================================
    async def _handle_order_event(self, event: OrderEvent):
        """处理从事件总线收到的系统订单"""
        if not self.trd_ctx: return
        
        logger.info(f"📤 收到发单请求: {event.action} {event.symbol} | 量: {event.quantity}")
        
        # 映射交易方向
        futu_side = TrdSide.BUY if event.action == ActionType.BUY else TrdSide.SELL
        
        # 将同步的网络发单请求，扔进线程池执行
        await asyncio.to_thread(
            self._place_futu_order,
            event.event_id if event.event_id is not None else "", 
            event.symbol, 
            event.price, 
            event.quantity, 
            futu_side
        )

    def _place_futu_order(self, local_order_id: str, symbol: str, price: float, qty: int, side: str):
        """同步发单核心逻辑"""
        # 🌟 核心修复：直接信任总线传来的 symbol (已经是 HK.03690 格式)，不要加任何前缀！
        futu_symbol = symbol

        if self.trd_ctx is None:
            logger.error("❌ 发单失败: 富途交易上下文未初始化")
            return
        
        aligned_price = round(float(price), 2)
        
        ret, data = self.trd_ctx.place_order(
            price=aligned_price,
            qty=qty,
            code=futu_symbol,
            trd_side=side,
            order_type=OrderType.NORMAL, # 普通限价单
            trd_env=self.trd_env, 
            fill_outside_rth=False,
        )
        if ret == RET_OK:
            # 防御性编程：显式判断 data 是否为 DataFrame，既安全又安抚了 IDE
            if isinstance(data, pd.DataFrame) and not data.empty:
                futu_order_id = str(data.iloc[0]['order_id'])
            
                # 🌟 核心绑定：记录内部 ID 与 券商 ID 的映射关系
                self.local_to_broker[local_order_id] = futu_order_id
                self.broker_to_local[futu_order_id] = local_order_id
                
                logger.info(f"✅ 富途发单成功 | 本地单号: {local_order_id} -> 券商单号: {futu_order_id}")
            else:
                # 这种情况通常是业务报错（比如账号不支持、钱不够）
                logger.error(f"❌ 富途业务拒绝 | 原因: {data}")
        else:
            logger.error(f"❌ 富途发单被拒: {data}")

    # ==========================================
    # 📥 回报链路：交易所 -> Futu底层线程 -> 转化为FillEvent -> 上总线
    # ==========================================
    def _process_futu_order_update(self, futu_order_data):
        """处理富途推回来的订单状态变更 (运行在 asyncio 主循环中)"""
        if not isinstance(futu_order_data, pd.DataFrame):
            return
        
        for _, row in futu_order_data.iterrows():
            status = row['order_status']
            # FILLED_ALL 表示全部成交
            if status == 'FILLED_ALL':
                # 剥离 "US." 前缀
                symbol = row['code'].replace("US.", "")
                fill_price = float(row['dealt_avg_price'])
                fill_qty = int(row['dealt_qty'])
                direction = ActionType.BUY if row['trd_side'] == 'BUY' else ActionType.SELL
                
                logger.info(f"💰 订单成交回报! {direction} {symbol} @ {fill_price} 数量: {fill_qty}")
                
                # 发布成交事件，通知风控和记账本更新
                fill_event = FillEvent(
                    timestamp=self.context.now_ts,
                    source_plugin="FutuBroker",
                    order_id=row['order_id'],
                    symbol=symbol,
                    filled_price=fill_price,
                    filled_quantity=fill_qty,
                    action=direction,
                    commission=float(row['dealt_avg_price']) * fill_qty * 0.0005 # 暂估手续费
                )
                self.event_bus.publish(fill_event)
                
    def _sync_account_and_positions(self):
        """向富途服务器请求绝对真实的资金与持仓，并广播给全系统"""
        if not hasattr(self, 'trd_ctx') or self.trd_ctx is None:
            return

        logger.info("🔄 [账本同步] 正在向富途底层发起绝对账本拉取请求...")
        
        # 1. 💰 查询真实资金 (Cash & Assets)
        ret_acc, data_acc = self.trd_ctx.accinfo_query(trd_env=self.trd_env, acc_id=self.acc_id)
        # 修复：判断 data_acc 是否为 DataFrame，避免 str 类型访问 empty 属性报错
        if ret_acc != 0 or not (isinstance(data_acc, pd.DataFrame) and not data_acc.empty):
            logger.error(f"❌ [账本同步] 资金查询失败: {data_acc}")
            return
            
        cash = float(data_acc.iloc[0]['cash'])
        market_val = float(data_acc.iloc[0]['market_val'])
        total_assets = float(data_acc.iloc[0]['total_assets'])
        
        # 2. 📦 查询真实持仓 (Positions)
        ret_pos, data_pos = self.trd_ctx.position_list_query(trd_env=self.trd_env, acc_id=self.acc_id)
        positions = {}
        # 修复：判断 data_pos 是否为 DataFrame，避免 str 类型访问 empty 属性报错
        if ret_pos == 0 and isinstance(data_pos, pd.DataFrame) and not data_pos.empty:
            for _, row in data_pos.iterrows():
                symbol = row['code']
                qty = int(row['qty'])
                if qty > 0: # 过滤掉数量为 0 的废弃仓位
                    positions[symbol] = qty
        elif ret_pos != 0:
            logger.error(f"❌ [账本同步] 持仓查询失败: {data_pos}")
            
        # 3. 🖨️ 打印震撼的真实账本信息
        logger.info(f"💼 [券商真实账本] 总资产: ${total_assets:,.2f} | 可用现金: ${cash:,.2f} | 持仓市值: ${market_val:,.2f}")
        if positions:
            logger.info(f"📦 [券商真实持仓] {positions}")
        else:
            logger.info("📦 [券商真实持仓] 当前空仓，资金极度安全。")
            
        # 4. 📢 组装并发布同步事件，强行覆盖本地产生幻觉的账本
        sync_event = AccountSyncEvent(
            event_id=f"SYNC_{int(time.time()*1000)}",
            source_plugin="FutuBroker",
            cash=cash,
            market_val=market_val,
            total_assets=total_assets,
            positions=positions
        )
        # 类型修正：强制转换为 BaseEvent 以适配 publish 方法的类型要求
        self.event_bus.publish(sync_event)  # type: ignore
        
    # ==========================================
    # 以下方法新增到 FutuBroker 类中
    # ==========================================
    def _publish_fill_event(self, symbol: str, fill_price: float, fill_qty: int, direction: str, futu_order_id: str, deal_id: str):
        """运行在主线程：将底层参数封装为标准的 FillEvent 并广播"""
        action_enum = ActionType.BUY if direction == 'BUY' else ActionType.SELL
        
        # 💡 费用估算模型：
        # 港股通常包含印花税 (0.1%)、平台费、佣金等。这里暂时简化为单边 0.15% (0.0015) 的综合摩擦成本。
        # 后续你可以拓展 Task 3.3，将这里的费用计算做成独立模块。
        estimated_commission = fill_price * fill_qty * 0.0015 
        
        # 🌟 核心反查：将富途的单号翻译回本地的 OrderEvent ID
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
        
        # 将成交回报推入事件总线
        self.event_bus.publish(fill_event)
        
        # 打印极具成就感的成交日志
        action_str = "🟢 买入" if action_enum == ActionType.BUY else "🔴 卖出"
        logger.info(f"💰 [实盘成交] {action_str} {symbol} | 成交量: {fill_qty}股 | 成交均价: ${fill_price:.3f} | 预估费用: ${estimated_commission:.2f}")
        
    def _sync_active_orders(self):
        """向富途服务器请求当前的活跃挂单（未完全成交的订单）"""
        if not hasattr(self, 'trd_ctx') or self.trd_ctx is None:
            return

        logger.info("🔄 [孤儿挂单回收] 正在扫描券商端遗留的活跃订单...")
        
        # 定义活跃订单的状态池（等待提交、提交中、已提交/排队中、部分成交）
        active_statuses = [
            OrderStatus.WAITING_SUBMIT,
            OrderStatus.SUBMITTING,
            OrderStatus.SUBMITTED,
            OrderStatus.FILLED_PART
        ]
        
        ret, data = self.trd_ctx.order_list_query(
            trd_env=self.trd_env, 
            acc_id=self.acc_id, 
            status_filter_list=active_statuses
        )
        
        if ret != RET_OK:
            logger.error(f"❌ [孤儿挂单回收] 活跃订单查询失败: {data}")
            return
            

        # 检查 data 是否为 DataFrame 类型
        import pandas as pd
        if not isinstance(data, pd.DataFrame):
            logger.error(f"❌ [孤儿挂单回收] 返回数据类型异常: {type(data)}，无法遍历订单。")
            return
        if data.empty:
            logger.info("✨ [孤儿挂单回收] 扫描完毕，网络中无任何游离挂单，系统极度干净。")
            return

        active_orders = []
        for _, row in data.iterrows():
            order_info = {
                "order_id": str(row.get('order_id', '')),
                "symbol": row.get('code', ''),
                "action": row.get('trd_side', ''),
                "qty": int(row.get('qty', 0)),
                "filled_qty": int(row.get('fill_qty', 0)),
                "price": float(row.get('price', 0)),
                "status": row.get('order_status', '')
            }
            active_orders.append(order_info)

        logger.warning(f"🚨 [孤儿挂单回收] 警报！捕获到 {len(active_orders)} 笔游离挂单！正在重新注入系统...")
        for o in active_orders:
            logger.warning(f"   ├─ 遗留单据: {o['action']} {o['qty']}股 {o['symbol']} @ ${o['price']} (已成: {o['filled_qty']}) | 状态: {o['status']}")
            
        # 组装并发布同步事件
        sync_event = ActiveOrdersSyncEvent(
            timestamp=self.context.now_ts,
            source_plugin="FutuBroker",
            active_orders=active_orders
        )
        self.event_bus.publish(sync_event)
        