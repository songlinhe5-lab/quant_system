from typing import Dict

import pytest
from src.plugins.domain_ports import IPortfolioService
from src.plugins.portfolio.mem_portfolio import MemoryPortfolio
from src.core.event_bus import EventBus
from src.core.component import BaseComponent
from src.core.context import SystemContext
from src.core.models import SignalEvent, ActionType
from src.plugins.portfolio.kelly_sizer import KellyPositionSizer
from src.plugins.domain_events import MacroRegimeChangeEvent

class MockPortfolio(IPortfolioService):
    """伪造一个拥有 10 万美金的资管网关"""
    @property
    def global_positions(self) -> Dict[str, int]:
        return {}
        
    @property
    def global_total_assets(self) -> float:
        return 100000.0

    @property
    def global_buying_power(self) -> float:
        return 0
    
    def get_global_symbol_qty(self, symbol: str) -> int:
        return 0

class MockContext(SystemContext):
    def __init__(self):
        # self.now_ts = 1700000000.0
        self.portfolio = MockPortfolio()
        self.lot_sizes = {"US.AAPL": 1, "HK.00700": 100}
        self.config = {"plugin_configs": {"KellyPositionSizer": {
            "win_loss_ratio": 1.5,
            "kelly_fraction_multiplier": 0.25, # 1/4 凯利
            "max_exposure_pct": 0.30
        }}}

class MockEventBus(EventBus):
    def __init__(self):
        self.events = []
    def subscribe(self, *args): pass
    def publish(self, event): self.events.append(event)

@pytest.fixture
async def kelly_sizer(system_context):
    """
    🌟 运用依赖注入：直接使用全局真实的 system_context，彻底抛弃脆弱的 MockContext！
    """
    # 为当前测试单独注入凯利配置
    if "plugin_configs" not in system_context.config:
        system_context.config["plugin_configs"] = {}
        
    system_context.config["plugin_configs"]["KellyPositionSizer"] = {
        "win_loss_ratio": 1.5,
        "kelly_fraction_multiplier": 0.25, # 1/4 凯利
        "max_exposure_pct": 0.30
    }
    # 挂载伪造的资管网关
    system_context.portfolio = MockPortfolio()
    
    sizer = KellyPositionSizer(context=system_context, event_bus=MockEventBus())
    sizer.on_init()
    await sizer.startup()
    return sizer

@pytest.mark.asyncio
async def test_kelly_math_calculation(kelly_sizer):
    """
    ⚔️ 凯利数学压测：验证注码计算的绝对准确性
    AI 给出 80% 胜率 (p=0.8)，系统盈亏比 b=1.5。
    全凯利 f* = p - (1-p)/b = 0.8 - 0.2/1.5 = 0.6667 (66.67%)
    系统配置了 1/4 凯利乘数 (0.25)，所以实际拨给比例 = 16.66%
    总资产 10万美金，预计动用资金 = 16666.67
    股价 100 块，预计买入 166 股。
    """
    signal = SignalEvent(
        symbol="US.AAPL", action=ActionType.BUY, suggested_quantity=100,
        price=100.0, confidence_score=80.0
    )
    
    await kelly_sizer.on_signal(signal)
    
    published_events = kelly_sizer.event_bus.events
    assert len(published_events) == 1
    
    order_req = published_events[0]
    # 断言：注码是否精确算出了 166 股
    assert order_req.quantity == 166

@pytest.mark.asyncio
async def test_kelly_macro_bear_crash(kelly_sizer):
    """
    ⚔️ 宏观联动压测：验证在崩盘态下，做多信号是否被物理熔断
    """
    # 模拟系统收到崩盘广播
    await kelly_sizer.on_macro_change(MacroRegimeChangeEvent(
        timestamp=0, source_plugin="", old_regime="",
        new_regime="BEAR_CRASH", vix_level=35.0, spy_trend="DOWN_TREND", rationale=""
    ))
    
    # 此时大模型依然发出了强烈的做多信号
    signal = SignalEvent(
        symbol="US.AAPL", action=ActionType.BUY, suggested_quantity=100,
        price=100.0, confidence_score=95.0
    )
    
    await kelly_sizer.on_signal(signal)
    
    # 断言：崩盘态下最大敞口变为 0，凯利引擎应直接丢弃信号，不再往下游发单
    assert len(kelly_sizer.event_bus.events) == 0