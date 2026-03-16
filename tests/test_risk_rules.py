from typing import Optional

import pytest
from src.core.models import ActionType
from src.plugins.domain_events import OrderRequestEvent
from src.plugins.risk.rules import DailyDrawdownKillSwitchRule, OrderContext, CapitalSizingRule, NakedShortRule, SymbolConcentrationRule, VaRBasedRiskRule

def create_mock_order_context(action: ActionType, price: float, qty: int, cash: float, 
                              total_assets: float = 100000.0, positions: Optional[dict] = None,  
                              lot_sizes: Optional[dict] = None, daily_pnl: float = 0.0, 
                              portfolio_var: float = 0.0) -> OrderContext:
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
        positions=positions or {},
        lot_sizes=lot_sizes or {},
        current_time=1700000000.0,
        daily_pnl_pct=daily_pnl,
        portfolio_var=portfolio_var
    )
    
# ==========================================
# 🛡️ 高阶防护锁测试 (4.2 核心校验)
# ==========================================

def test_daily_drawdown_kill_switch():
    """⚔️ 压测：单日最大回撤熔断 (拔网线)"""
    rule = DailyDrawdownKillSwitchRule(max_drawdown_limit=-0.05) # 5% 熔断
    
    # 场景 1：今日微盈 (+2%)，允许买入
    ctx_ok = create_mock_order_context(ActionType.BUY, 100.0, 10, 5000.0, daily_pnl=0.02)
    rule.evaluate(ctx_ok)
    assert ctx_ok.is_rejected is False

    # 场景 2：今日暴跌 (-6%)，触发熔断，拒绝买入
    ctx_kill = create_mock_order_context(ActionType.BUY, 100.0, 10, 5000.0, daily_pnl=-0.06)
    rule.evaluate(ctx_kill)
    assert ctx_kill.is_rejected is True
    assert "拔网线熔断" in ctx_kill.reject_reason

    # 场景 3：熔断状态下允许卖出 (止损救命)
    ctx_sell = create_mock_order_context(ActionType.SELL, 100.0, 10, 5000.0, daily_pnl=-0.06)
    rule.evaluate(ctx_sell)
    assert ctx_sell.is_rejected is False

def test_var_based_risk_rule():
    """⚔️ 压测：基于 VaR 的风险拦截"""
    rule = VaRBasedRiskRule(var_limit_ratio=0.10) # VaR 不能超过总资产 10%
    
    # 场景 1：VaR 占比 5% (安全)，允许加仓
    ctx_safe = create_mock_order_context(ActionType.BUY, 100.0, 10, 5000.0, total_assets=100000.0, portfolio_var=5000.0)
    rule.evaluate(ctx_safe)
    assert ctx_safe.is_rejected is False

    # 场景 2：VaR 占比 12% (风险过载)，禁止买入
    ctx_danger = create_mock_order_context(ActionType.BUY, 100.0, 10, 5000.0, total_assets=100000.0, portfolio_var=12000.0)
    rule.evaluate(ctx_danger)
    assert ctx_danger.is_rejected is True
    assert "VaR 预警" in ctx_danger.reject_reason

def test_symbol_concentration_rule():
    """⚔️ 压测：单一标的极值仓位锁 (Concentration Check)"""
    rule = SymbolConcentrationRule(max_weight=0.20) # 单个标的最高 20% 权重
    total_assets = 100000.0

    # 场景 1：当前持仓 0，买入 15000 元 (15%)，允许
    ctx_new = create_mock_order_context(ActionType.BUY, 100.0, 150, 20000.0, total_assets=total_assets, positions={"HK.00700": 0})
    rule.evaluate(ctx_new)
    assert ctx_new.is_rejected is False

    # 场景 2：已有 100 股 (10k)，再买 150 股 (15k)，总权重 25% > 20%，拦截
    ctx_heavy = create_mock_order_context(ActionType.BUY, 100.0, 150, 20000.0, total_assets=total_assets, positions={"HK.00700": 100})
    rule.evaluate(ctx_heavy)
    assert ctx_heavy.is_rejected is True
    assert "超过单一标的极值限制" in ctx_heavy.reject_reason

# ==========================================
# 🛡️ 基础物理规则测试 (存量逻辑回归)
# ==========================================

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