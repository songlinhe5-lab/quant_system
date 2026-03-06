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
    OpenHKTradeContext,     # 👈 港股专用上下文
    TrdEnv, 
    TrdSide, 
    OrderType, 
    TradeOrderHandlerBase, 
    RET_OK
)
import pandas as pd

from src.core.models import ActionType, OrderEvent, FillEvent
from src.core.event_bus import EventBus
from src.core.context import SystemContext

load_dotenv()
logger = logging.getLogger("FutuBroker")

class FutuBroker:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        self.config = self.context.config.get("plugin_configs", {}).get("FutuBroker", {})
        
        self.host = self.config.get("host", "127.0.0.1")
        self.port = self.config.get("port", 11111)
        self.market = self.config.get("market", "US")
        
        # ⚠️ 强制安全校验：判断是模拟盘还是实盘
        env_str = self.config.get("trd_env", "SIMULATE").upper()
        self.trd_env = TrdEnv.REAL if env_str == "REAL" else TrdEnv.SIMULATE
        
        self.unlock_pwd = os.getenv("FUTU_UNLOCK_PWD", "")
        self.trd_ctx = None
        
        # 获取当前 asyncio 的事件循环，用于将富途的子线程回调推送到主异步循环
        self.loop = asyncio.get_event_loop()

    async def startup(self) -> None:
        """异步启动：将同步连接过程放入线程池，避免阻塞系统点火"""
        logger.info(f"🔗 正在连接富途 FutuOpenD [{self.host}:{self.port}] | 模式: {self.trd_env}")
        
        try:
            # 在后台线程初始化富途连接
            await asyncio.to_thread(self._init_futu_context)
            
            # 订阅内部的下单事件 (监听到 AI 发出的 OrderEvent，就执行物理发单)
            self.event_bus.subscribe(OrderEvent, self._handle_order_event)
            
            logger.info("🟢 富途券商通道已打通！等待接收交易指令...")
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
            event.symbol, 
            event.price, 
            event.quantity, 
            futu_side
        )

    def _place_futu_order(self, symbol: str, price: float, qty: int, side: str):
        """同步发单核心逻辑"""
        # 注意富途的标的格式，美股需要加前缀 "US."
        futu_symbol = f"US.{symbol}" if not symbol.startswith("US.") else symbol

        if self.trd_ctx is None:
            logger.error("❌ 发单失败: 富途交易上下文未初始化")
            return
        
        ret, data = self.trd_ctx.place_order(
            price=price,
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
                order_id = data.iloc[0]['order_id']
                logger.info(f"✅ 富途发单成功 | 订单号: {order_id}")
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
                    event_id=f"FILL_{symbol}_{int(time.time()*1000)}",
                    source_plugin="FutuBroker",
                    order_id=row['order_id'],
                    symbol=symbol,
                    filled_price=fill_price,
                    filled_quantity=fill_qty,
                    action=direction,
                    commission=float(row['dealt_avg_price']) * fill_qty * 0.0005 # 暂估手续费
                )
                self.event_bus.publish(fill_event)