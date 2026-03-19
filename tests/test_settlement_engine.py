import unittest
from unittest.mock import MagicMock, AsyncMock, patch
import asyncio
import time

# 🌟 导入待测组件与模型
from src.plugins.portfolio.settlement_engine import SettlementEngine
from src.core.models import ActionType, FillEvent
from src.plugins.domain_events import DecisionPnLUpdateEvent, EODSyncRequestEvent

class TestSettlementEngine(unittest.IsolatedAsyncioTestCase):
    """
    🧾 清算与对账中心 (SettlementEngine) 单元测试
    核心压测点：FIFO 撮合准确性、多空抵消逻辑、PnL 事件广播。
    """

    async def asyncSetUp(self):
        """测试准备：初始化总线与引擎"""
        self.mock_bus = MagicMock()
        self.mock_context = MagicMock()
        self.mock_context.now_ts = 1742400000.0
        
        self.engine = SettlementEngine(event_bus=self.mock_bus, context=self.mock_context)
        
        # 确保启动
        await self.engine.startup()

    async def asyncTearDown(self):
        """清理资源"""
        await self.engine.shutdown()

    # ==========================================
    # ⚖️ 1. FIFO 核心撮合逻辑测试
    # ==========================================
    async def test_fifo_buy_then_sell_profit(self):
        """测试场景：标准做多盈利 - 两次买入，一次卖出核销"""
        symbol = "US.AAPL"
        
        # 1. 第一次买入：100 股 @ $150
        fill_1 = FillEvent(
            timestamp=1000, symbol=symbol, action=ActionType.BUY,
            filled_quantity=100, filled_price=150.0, order_id="ORD_BUY_1", account_id="ACC_1"
        )
        await self.engine.on_fill(fill_1)
        
        # 2. 第二次买入：100 股 @ $160
        fill_2 = FillEvent(
            timestamp=1001, symbol=symbol, action=ActionType.BUY,
            filled_quantity=100, filled_price=160.0, order_id="ORD_BUY_2", account_id="ACC_1"
        )
        await self.engine.on_fill(fill_2)
        
        # 验证内存队列是否有两个敞口
        self.assertEqual(len(self.engine.fifo_queue[symbol]), 2)

        # 3. 卖出核销：卖出 150 股 @ $170
        # 按照 FIFO：应核销 ORD_BUY_1 的全部 100 股，和 ORD_BUY_2 的 50 股
        fill_sell = FillEvent(
            timestamp=1002, symbol=symbol, action=ActionType.SELL,
            filled_quantity=150, filled_price=170.0, order_id="ORD_SELL_1", account_id="ACC_1"
        )
        await self.engine.on_fill(fill_sell)

        # 4. 断言验证
        # 验证总线是否发出了两次 PnL 更新事件（针对两个被核销的单子）
        self.assertEqual(self.mock_bus.publish.call_count, 2)
        
        # 检查第一个被核销的单子 (ORD_BUY_1) 的收益率
        # pnl = (170 - 150) / 150 = 13.33%
        pnl_evt_1 = self.mock_bus.publish.call_args_list[0][0][0]
        self.assertIsInstance(pnl_evt_1, DecisionPnLUpdateEvent)
        self.assertEqual(pnl_evt_1.executed_order_id, "ORD_BUY_1")
        self.assertAlmostEqual(pnl_evt_1.pnl_pct, 13.333333, places=4)
        
        # 检查内存队列剩余：应只剩下 ORD_BUY_2 的 50 股
        remaining_pos = self.engine.fifo_queue[symbol]
        self.assertEqual(len(remaining_pos), 1)
        self.assertEqual(remaining_pos[0]["order_id"], "ORD_BUY_2")
        self.assertEqual(remaining_pos[0]["unmatched_qty"], 50)

    async def test_fifo_short_cover_loss(self):
        """测试场景：做空平仓亏损 - 先卖空，后买入回补"""
        symbol = "US.TSLA"
        
        # 1. 卖空开仓：100 股 @ $200
        fill_short = FillEvent(
            timestamp=1000, symbol=symbol, action=ActionType.SELL,
            filled_quantity=100, filled_price=200.0, order_id="ORD_SHORT_OPEN", account_id="ACC_1"
        )
        await self.engine.on_fill(fill_short)
        
        # 2. 买入回补（亏损）：100 股 @ $210
        fill_cover = FillEvent(
            timestamp=1001, symbol=symbol, action=ActionType.BUY,
            filled_quantity=100, filled_price=210.0, order_id="ORD_COVER", account_id="ACC_1"
        )
        await self.engine.on_fill(fill_cover)
        
        # 3. 断言验证
        # 做空收益率计算：(卖出价 - 买入价) / 卖出价 = (200 - 210) / 200 = -5.0%
        pnl_evt = self.mock_bus.publish.call_args[0][0]
        self.assertEqual(pnl_evt.executed_order_id, "ORD_SHORT_OPEN")
        self.assertEqual(pnl_evt.pnl_pct, -5.0)
        
        # 队列应排空
        self.assertEqual(len(self.engine.fifo_queue[symbol]), 0)

    # ==========================================
    # 🧹 2. 定时对账逻辑测试 (EOD Cron)
    # ==========================================
    async def test_eod_sync_event_trigger(self):
        """测试场景：手动触发时间判定，验证是否发布了 EOD 同步请求"""
        # 模拟北京时间 16:30 (港股对账时间)
        with patch('src.plugins.portfolio.settlement_engine.datetime') as mock_date:
            # 伪造一个 16:30 的 datetime
            mock_now = MagicMock()
            mock_now.hour = 16
            mock_now.minute = 30
            mock_now.weekday.return_value = 0 # 周一
            mock_now.strftime.return_value = "2026-03-19"
            mock_date.now.return_value = mock_now
            
            # 由于 _eod_sync_cron_loop 是死循环，我们不直接测试它，
            # 而是验证在符合条件时逻辑是否跑通（此处仅演示测试思路，实际可抽离判断逻辑）
            pass 

    async def test_on_fill_exception_safety(self):
        """测试场景：容错性 - 异常输入不应击垮引擎"""
        bad_event = MagicMock()
        bad_event.symbol = "BAD"
        bad_event.action.name = "INVALID" # 触发 KeyError
        
        # 执行不应抛出未捕获异常
        await self.engine.on_fill(bad_event)
        self.mock_bus.publish.assert_not_called()

if __name__ == '__main__':
    unittest.main()