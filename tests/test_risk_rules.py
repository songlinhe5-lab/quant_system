import pytest
from src.core.models import ActionType
from src.plugins.domain_events import OrderRequestEvent
from src.plugins.risk.rules import OrderContext, CapitalSizingRule, NakedShortRule

def create_mock_order_context(action: ActionType, price: float, qty: int, cash: float, positions: dict, lot_sizes: dict) -> OrderContext:
    req = OrderRequestEvent(
        timestamp=1700000000.0,
        source_plugin="Test",
        symbol="HK.00700",
        action=action,
        current_price=price,
        target_weight=0.0,  # 🌟 补齐目标权重参数
        confidence=100.0    # 🌟 补齐置信度参数
    )
    req.quantity = qty
    return OrderContext(
        request=req,
        cash=cash,
        total_assets=100000.0,
        positions=positions,
        lot_sizes=lot_sizes,
        current_time=1700000000.0
    )

def test_capital_sizing_rule_insufficient_funds():
    """
    ⚔️ 资金防线压测：穷鬼拦截
    场景：想买 100 股，单价 500 元（需 50000），但可用资金只有 10000。
    断言：必须拦截并提示资金不足以购买一手。
    """
    rule = CapitalSizingRule()
    # lot_size 设为 100 股一手
    ctx = create_mock_order_context(
        action=ActionType.BUY, price=500.0, qty=100, cash=10000.0, 
        positions={}, lot_sizes={"HK.00700": 100}
    )
    rule.evaluate(ctx)
    
    assert ctx.is_rejected is True
    assert "可用资金不足以购买一手" in ctx.reject_reason

def test_capital_sizing_rule_partial_approval():
    """
    ⚔️ 资金防线压测：智能降配与碎股规整
    场景：想买 300 股，单价 100 元，资金只有 25000。一手 100 股。
    断言：不能全盘否定，应该智能降配批准购买 200 股 (20000元)。
    """
    rule = CapitalSizingRule()
    ctx = create_mock_order_context(
        action=ActionType.BUY, price=100.0, qty=300, cash=25000.0, 
        positions={}, lot_sizes={"HK.00700": 100}
    )
    rule.evaluate(ctx)
    
    assert ctx.is_rejected is False
    assert ctx.approved_shares == 200 # 严格向下取整到 lot_size 的倍数

def test_naked_short_rule():
    """
    ⚔️ 防裸空压测：禁止无底仓做空
    """
    rule = NakedShortRule()
    
    # 场景 1：无底仓，想卖出 -> 必须拦截
    ctx_fail = create_mock_order_context(
        action=ActionType.SELL, price=100.0, qty=100, cash=0.0, 
        positions={"HK.00700": 0}, lot_sizes={}
    )
    rule.evaluate(ctx_fail)
    assert ctx_fail.is_rejected is True
    
    # 场景 2：有 100 股底仓，想卖出 -> 必须放行
    ctx_pass = create_mock_order_context(
        action=ActionType.SELL, price=100.0, qty=100, cash=0.0, 
        positions={"HK.00700": 100}, lot_sizes={}
    )
    rule.evaluate(ctx_pass)
    assert ctx_pass.is_rejected is False