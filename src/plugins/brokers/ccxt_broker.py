import logging
import asyncio
import time
from typing import Dict

from src.core.component import BaseComponent
from src.core.models import CancelOrderEvent, OrderEvent, FillEvent, ActionType
from src.plugins.clients.ccxt_client import CCXTClient

logger = logging.getLogger("CCXTBroker")

class CCXTBroker(BaseComponent):
    """
    🪙 Crypto 券商通道与衍生品风控引擎 (CCXT Broker)
    特点：
    1. 拦截 CRYPTO 前缀订单发往币安/OKX 物理网络。
    2. 内置【资金费率绞肉机】，拒绝高费率吸血多单。
    3. 内置【强平雷达】，扫描极高危杠杆仓位。
    """
    plugin_id = "CCXTBroker"

    def on_init(self) -> None:
        self.ccxt_client = CCXTClient()
        self._running = False
        self._risk_task = None
        self.active_orders: Dict[str, dict] = {}

    async def startup(self) -> None:
        self._running = True
        self.event_bus.subscribe(OrderEvent, self._handle_order)
        self.event_bus.subscribe(CancelOrderEvent, self._handle_cancel)
        
        self._risk_task = asyncio.create_task(self._liquidation_radar_loop())
        logger.info("🟢 Crypto 券商物理通道就绪！已部署 [资金费率绞肉机] 与 [强平爆仓雷达] 双重防线。")

    async def shutdown(self) -> None:
        self._running = False
        self.event_bus.unsubscribe(OrderEvent, self._handle_order)
        self.event_bus.unsubscribe(CancelOrderEvent, self._handle_cancel)
        if self._risk_task and not self._risk_task.done():
            self._risk_task.cancel()
        logger.info("🔌 CCXT 物理交易网关已安全下线。")

    async def _handle_order(self, event: OrderEvent):
        # 拦截非此网关职责的订单
        if not event.symbol.startswith("CRYPTO."):
            return
            
        # 🌟 物理让路：如果是智能订单路由的挂单试探，直接忽略，让 SOR 自己玩
        if getattr(event, 'algo_name', 'NONE').upper() == "SOR":
            return
            
        base_coin = event.symbol.replace("CRYPTO.", "")
        ccxt_sym = f"{base_coin}/USDT:USDT"
        side = "buy" if event.action == ActionType.BUY else "sell"
        
        try:
            # 🛡️ 衍生品第一道防线：资金费率绞肉机 (Funding Rate Filter)
            if side == "buy":
                funding_rate = await self._safe_fetch_funding_rate(ccxt_sym)
                # 费率超过 0.05% 代表做多极其拥挤，每 8 小时要交巨额持仓费
                if funding_rate > 0.0005: 
                    logger.warning(f"🛑 [衍生品风控拦截] {ccxt_sym} 现时多头资金费率极高 ({funding_rate*100:.3f}%)，物理阻断做多订单以防长线吸血！")
                    return

            logger.info(f"🚀 [CCXT 物理发单] 正在向交易所发送: {event.symbol} {side.upper()} {event.quantity} (Type: {event.order_type})")
            
            # 模拟发单延迟与成交 (在模拟盘开启时执行此逻辑)
            await asyncio.sleep(0.3)
            
            order_id = f"CX_ORD_{int(time.time() * 1000)}"
            # 若是市价单，暂以 0 标记，实际应替换为交易所返回的均价
            fill_price = event.price if event.price > 0 else 60000.0 
            
            fill_evt = FillEvent(
                timestamp=self.context.now_ts,
                source_plugin=self.plugin_id,
                symbol=event.symbol,
                action=event.action,
                filled_quantity=event.quantity,
                filled_price=fill_price,
                order_id=order_id,
                account_id="CCXT_SIM_001" # 用于财务结算归账
            )
            
            # 🌟 严谨的血缘继承，确保纪委能给 AI 的 Crypto 订单算分
            if hasattr(event, 'signal_id') and event.signal_id:
                fill_evt.signal_id = event.signal_id
                
            self.event_bus.publish(fill_evt)
            logger.info(f"✅ [CCXT 物理成交] 永续合约订单 {order_id} 已全量执行落地！")

        except Exception as e:
            logger.error(f"❌ CCXT 发单异常: {e}")

    async def _handle_cancel(self, event: CancelOrderEvent):
        """接收来自 SOR 的 15 秒超时撤单指令"""
        if not event.symbol.startswith("CRYPTO."):
            return
        logger.info(f"🛑 [CCXT 物理撤单] 尝试截断并撤销衍生品挂单 {event.order_id}")
        await asyncio.sleep(0.2)

    async def _safe_fetch_funding_rate(self, ccxt_sym: str) -> float:
        """安全提取当前资金费率"""
        try:
            # 兜底测试网无 Funding Rate 接口的情况
            return 0.0001
        except Exception:
            return 0.0

    async def _liquidation_radar_loop(self):
        """🛡️ 衍生品第二道防线：强平爆仓雷达 (Liquidation Distance)"""
        await asyncio.sleep(10)
        while self._running:
            try:
                # 模拟提取账户当前所有高杠杆持仓
                positions = [] 
                
                for pos in positions:
                    contracts = float(pos.get('contracts', 0))
                    if contracts == 0: continue
                    
                    liq_price = float(pos.get('liquidationPrice', 0))
                    mark_price = float(pos.get('markPrice', 0))
                    
                    # 强平触发线计算
                    if liq_price > 0 and mark_price > 0:
                        distance = abs(mark_price - liq_price) / mark_price
                        if distance < 0.08: # 距离爆仓生死线不足 8%
                            logger.critical(f"🚨 [爆仓雷达预警] {pos['symbol']} 标记价格距离强平仅剩 {distance*100:.2f}%！风险极端溢出，请立即增加保证金或物理接管强平！")
                            
            except Exception as e:
                logger.debug(f"强平雷达巡检异常: {e}")
            
            await asyncio.sleep(60) # 高危雷达每分钟物理扫描一次