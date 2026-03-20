import logging
import asyncio
import time
from typing import Dict, Any
from futu import RET_OK

from src.core.component import BaseComponent
from src.core.models import CancelOrderEvent, OrderEvent, FillEvent
from src.plugins.clients.futu.futu_client import FutuClient

logger = logging.getLogger("SmartOrderRouter")

class SmartOrderRouter(BaseComponent):
    """
    🔀 智能订单路由引擎 (Smart Order Router - SOR)
    职责：
    1. 拦截被风控放行且 algo_name="SOR" 的最终订单。
    2. 微观博弈：获取实时盘口，以 LIMIT (限价单) 挂在买一/卖一充当 Maker。
    3. 倒计时追踪：潜伏 15 秒，若未完全成交，强制撤单并转发 MARKET (市价单) 追击。
    """
    plugin_id = "SmartOrderRouter"

    def on_init(self) -> None:
        # 追踪正在潜伏的 Maker 订单状态: futu_order_id -> 状态字典
        self.active_makers: Dict[str, Dict[str, Any]] = {}
        self.futu_client = FutuClient()
        self._running = False

    async def startup(self) -> None:
        self._running = True
        self.event_bus.subscribe(OrderEvent, self.on_order_event)
        self.event_bus.subscribe(FillEvent, self.on_fill_event)
        logger.info("🔀 智能订单路由 (SOR) 引擎已点火，微观结构猎手上线！")

    async def shutdown(self) -> None:
        self._running = False
        logger.info("🔀 智能订单路由引擎已静默。")

    async def on_order_event(self, event: OrderEvent):
        # 仅拦截指定为 SOR 的订单
        if not self._running or event.algo_name.upper() != "SOR":
            return
            
        asyncio.create_task(self._execute_sor_state_machine(event))

    async def _execute_sor_state_machine(self, event: OrderEvent):
        symbol = event.symbol
        qty = event.quantity
        action = event.action.name
        
        logger.info(f"🎯 [SOR 路由接管] 开始微观猎杀: {symbol} {action} {qty} 股")

        # ==========================================
        # 状态 1：探测盘口，寻找最优潜伏价
        # ==========================================
        maker_price = event.price
        if getattr(self.futu_client, 'is_connected', False):
            ret, data = await asyncio.to_thread(self.futu_client.get_order_book, symbol, num=1)
            if ret == RET_OK:
                try:
                    if action == "BUY" and data.get('Bid'):
                        maker_price = data['Bid'][0][0] # 抢占买一价
                    elif action == "SELL" and data.get('Ask'):
                        maker_price = data['Ask'][0][0] # 抢占卖一价
                except Exception:
                    pass
                    
        logger.debug(f"⚖️ [SOR 潜伏] 锁定 {action} 一档极值价: ${maker_price:.3f}")

        # ==========================================
        # 状态 2：发射 LIMIT Maker 订单
        # ==========================================
        sor_order_id = f"SOR_{int(time.time()*1000)}"
        
        maker_event = OrderEvent(
            timestamp=self.context.now_ts, source_plugin=self.plugin_id,
            symbol=symbol, action=event.action, quantity=qty,
            price=maker_price, order_type="LIMIT",
            signal_id=event.signal_id, 
            algo_name="NONE" # 🌟 发给底层券商必须是 NONE，防止再次被自己拦截
        )
        maker_event.event_id = sor_order_id
        
        # 注册状态追踪
        self.active_makers[sor_order_id] = {
            "target_qty": qty, "filled_qty": 0, "symbol": symbol, "status": "PENDING"
        }
        
        # 将限价单投递给底层 FutuBroker
        self.event_bus.publish(maker_event)

        # ==========================================
        # 状态 3：15 秒生死倒计时
        # ==========================================
        wait_seconds = 15
        for _ in range(wait_seconds * 2): # 0.5 秒查一次，最高等 15 秒
            if not self._running: return
            await asyncio.sleep(0.5)
            
            # 检查成交回调中更新的状态
            state = self.active_makers.get(sor_order_id)
            if not state or state["filled_qty"] >= qty:
                logger.info(f"✅ [SOR 完胜] {symbol} {action} Maker 订单完美成交，0 滑点提取流动性！")
                self.active_makers.pop(sor_order_id, None)
                return

        # ==========================================
        # 状态 4：超时未满仓，撤单转市价追击
        # ==========================================
        state = self.active_makers.get(sor_order_id)
        if state:
            remaining_qty = state["target_qty"] - state["filled_qty"]
            logger.warning(f"⏳ [SOR 超时] {symbol} 潜伏 15 秒未完全成交。撤销限价单，剩余 {remaining_qty} 股转入市价 (MARKET) 追击！")
            
            # 1. 物理撤销挂在盘口的残单
            market = "HK" if symbol.startswith("HK.") else "US"
            self.event_bus.publish(CancelOrderEvent(
                timestamp=self.context.now_ts, source_plugin=self.plugin_id,
                symbol=symbol, order_id=sor_order_id, market=market
            ))
            
            # 留给券商处理撤单的时间缓冲
            await asyncio.sleep(1.0)
            
            # 2. 发射 MARKET 兜底单保证成交
            taker_event = OrderEvent(
                timestamp=self.context.now_ts, 
                source_plugin=self.plugin_id,
                symbol=symbol, 
                action=event.action, 
                quantity=remaining_qty,
                price=event.price, # ✅ 🌟 修复点：改用 AI 传过来的原始有效参考价
                order_type="MARKET",
                signal_id=event.signal_id, 
                algo_name="NONE"
            )
            self.event_bus.publish(taker_event)
            
            self.active_makers.pop(sor_order_id, None)

    async def on_fill_event(self, event: FillEvent):
        """实时捕获成交，更新倒计时判定状态"""
        if event.order_id in self.active_makers:
            self.active_makers[event.order_id]["filled_qty"] += event.filled_quantity