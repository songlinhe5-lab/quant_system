import unittest
from unittest.mock import MagicMock, AsyncMock, patch, PropertyMock
import asyncio
import pandas as pd
import time
from futu import RET_OK, RET_ERROR, TrdSide, OrderType, OrderStatus

# 🌟 导入待测组件与模型
from src.plugins.brokers.futu_broker import FutuBroker, align_hk_tick_size
from src.core.models import OrderEvent, ActionType, OrderState

class TestFutuBroker(unittest.IsolatedAsyncioTestCase):
    """
    🏦 FutuBroker (v6.6 统一上下文版) 核心单元测试
    覆盖：统一上下文初始化、订单血缘穿透、V6.5+ 财务对账、异步分发防御。
    """

    async def asyncSetUp(self):
        """测试准备：全量伪造总线、上下文与物理柜台引用"""
        self.mock_bus = MagicMock()
        self.mock_context = MagicMock()
        self.mock_context.now_ts = 1742400000.0  # 固定时间戳
        self.mock_context.config = {
            "plugin_configs": {
                "FutuBroker": {
                    "host": "127.0.0.1",
                    "port": 11111,
                    "markets": ["HK", "US"],
                    "trd_env": "SIMULATE"
                }
            }
        }

        # 🌟 核心拦截：阻止 Futu SDK 真正发起 TCP 连接
        with patch('src.plugins.brokers.futu_broker.OpenSecTradeContext') as mock_ctx_class:
            self.broker = FutuBroker(event_bus=self.mock_bus, context=self.mock_context)
            self.broker.on_init()
            
            # 拿到两个模拟的物理上下文实例
            self.mock_hk_ctx = MagicMock()
            self.mock_us_ctx = MagicMock()
            
            # 模拟 get_acc_list 返回，确保探测器能拿到模拟账号
            mock_acc_df = pd.DataFrame([{
                'acc_id': 12345, 'trd_env': 1, 'sim_acc_type': 1, 
                'trdmarket_authlist': 'HK,US'
            }])
            self.mock_hk_ctx.get_acc_list.return_value = (RET_OK, mock_acc_df)
            self.mock_us_ctx.get_acc_list.return_value = (RET_OK, mock_acc_df)

            # 让 Patch 返回我们的模拟实例
            mock_ctx_class.side_effect = [self.mock_hk_ctx, self.mock_us_ctx]
            
            # 物理点火
            await self.broker.startup()

    async def asyncTearDown(self):
        """清理资源"""
        await self.broker.shutdown()

    # ==========================================
    # 1. 基础工具与初始化测试
    # ==========================================
    def test_align_hk_tick_size(self):
        """测试港股价位规整算法是否符合联交所步长"""
        self.assertEqual(align_hk_tick_size(520.33), 520.50)  # > 500
        self.assertEqual(align_hk_tick_size(150.24), 150.20)  # > 100
        self.assertEqual(align_hk_tick_size(8.1234), 8.12)    # < 20

    def test_init_contexts_logic(self):
        """验证是否正确初始化了 OpenSecTradeContext 并挂载了处理器"""
        self.assertIn("HK", self.broker.trd_ctxs)
        self.assertIn("US", self.broker.trd_ctxs)
        # 验证是否至少挂载了 Deal 和 Order 两个 Handler
        self.assertEqual(self.mock_hk_ctx.set_handler.call_count, 2)

    # ==========================================
    # 2. 核心交易链路与血缘穿透测试
    # ==========================================
    async def test_place_order_and_bloodline_mapping(self):
        """测试场景：发单成功并正确建立 signal_id -> order_id 的血缘映射"""
        # 1. 构造一个来自 AI 的意向订单事件
        order_evt = OrderEvent(
            timestamp=time.time(),
            signal_id="AI_SIGNAL_999",
            symbol="HK.00700",
            action=ActionType.BUY,
            quantity=100,
            price=400.0,
            event_id="LOCAL_ORD_001"
        )
        order_evt.signal_id = "AI_SIGNAL_999" # 注入血缘 ID
        
        # 2. 模拟物理柜台返回发单成功
        mock_resp_df = pd.DataFrame([{'order_id': 'FUTU_POS_888'}])
        self.mock_hk_ctx.place_order.return_value = (RET_OK, mock_resp_df)

        # 3. 执行发单
        await self.broker._handle_order_event(order_evt)

        # 4. 断言验证
        # 验证物理参数是否经过规整 (HK.00700 价格 400.0)
        self.mock_hk_ctx.place_order.assert_called()
        # 🌟 核心验证：血缘映射表是否已成功挂载
        self.assertIn("FUTU_POS_888", self.broker.order_signal_map)
        self.assertEqual(self.broker.order_signal_map["FUTU_POS_888"], "AI_SIGNAL_999")

    async def test_fill_event_carries_signal_id(self):
        """测试场景：成交回报触发时，能否从映射表中提取并发布带 signal_id 的 FillEvent"""
        # 1. 人为预置血缘映射
        futu_oid = "FUTU_POS_888"
        self.broker.order_signal_map[futu_oid] = "AI_SIGNAL_999"
        self.broker.broker_to_local[futu_oid] = "LOCAL_ORD_001"

        # 2. 模拟 Handler 触发成交分发
        # 这里的 symbol, price, qty 等对应 _publish_fill_event 的入参
        self.broker._publish_fill_event(
            symbol="HK.00700", fill_price=405.0, fill_qty=100, 
            direction="BUY", futu_order_id=futu_oid, deal_id="DEAL_123", acc_id="12345"
        )

        # 3. 验证总线接收到的事件
        self.mock_bus.publish.assert_called()
        published_evt = self.mock_bus.publish.call_args[0][0]
        
        # 🌟 核心断言：signal_id 必须成功带回，否则 DataRecorder 无法回写 PnL
        self.assertEqual(published_evt.signal_id, "AI_SIGNAL_999")
        self.assertEqual(published_evt.order_id, "LOCAL_ORD_001")

    # ==========================================
    # 3. V6.5 财务与风控协议测试
    # ==========================================
    async def test_sync_cash_flow_dispatch(self):
        """测试场景：验证现金流同步逻辑是否能正确过滤模拟盘提示并发布事件"""
        # 模拟物理返回两条流水
        mock_flow_df = pd.DataFrame([{
            'cashflow_id': 'CF1', 'clearing_date': '2026-03-19', 'currency': 'HKD',
            'cashflow_amount': 5000.0, 'cashflow_type': 'DIVIDEND'
        }])
        self.mock_hk_ctx.get_acc_cash_flow.return_value = (RET_OK, mock_flow_df)

        # 执行同步
        await asyncio.to_thread(self.broker._sync_cash_flow, "HK", "2026-03-19")

        # 验证总线是否收到 CashFlowSyncEvent
        self.mock_bus.publish.assert_called()
        event = self.mock_bus.publish.call_args[0][0]
        self.assertEqual(event.account_id, "12345")
        self.assertEqual(len(event.cashflows), 1)

    async def test_query_trading_limits_flow(self):
        """测试场景：验证个股极限购买力测算数据的提取"""
        mock_limit_df = pd.DataFrame([{
            'max_cash_buy': 10000, 'max_cash_and_margin_buy': 25000,
            'max_sell_short': 5000, 'long_required_im': 0.15
        }])
        self.mock_us_ctx.acctradinginfo_query.return_value = (RET_OK, mock_limit_df)

        # 执行查询
        await asyncio.to_thread(self.broker._query_trading_limits, "US.NVDA", 900.0)

        # 验证发布的测算数据是否准确对齐
        event = self.mock_bus.publish.call_args[0][0]
        self.assertEqual(event.limits[0]["max_margin_buy"], 25000.0)
        self.assertEqual(event.limits[0]["symbol"], "US.NVDA")

    # ==========================================
    # 4. 鲁棒性与异常防御测试
    # ==========================================
    async def test_safe_query_mock_interception(self):
        """测试场景：验证 _safe_query 对 MagicMock 产生的伪数据的拦截能力"""
        # 当物理接口意外返回了一个 MagicMock（常见于未配置好 Mock 的测试环境）
        # _safe_query 应该识别并返回 RET_ERROR
        ret, data = self.broker._safe_query(lambda: MagicMock())
        self.assertEqual(ret, RET_ERROR)

    async def test_account_detector_simulation_filter(self):
        """测试场景：验证模拟盘环境下，探测器是否精准锁定了股票账户(sim_acc_type=1)"""
        # 构造混合账户列表 (1:股票, 2:期权)
        mixed_acc_df = pd.DataFrame([
            {'acc_id': 888, 'trd_env': 1, 'sim_acc_type': 2}, # 期权
            {'acc_id': 999, 'trd_env': 1, 'sim_acc_type': 1}  # 股票 (Target)
        ])
        self.mock_hk_ctx.get_acc_list.return_value = (RET_OK, mixed_acc_df)
        
        # 清理缓存
        self.broker._resolved_acc_ids.clear()
        
        real_id = self.broker._get_real_acc_id(self.mock_hk_ctx, "HK")
        
        # 🌟 核心断言：必须跳过 888，锁定 999
        self.assertEqual(real_id, 999)

if __name__ == '__main__':
    unittest.main()