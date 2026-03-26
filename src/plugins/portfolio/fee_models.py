import math
from dataclasses import dataclass
from typing import Dict

@dataclass
class FeeResult:
    total_fee: float
    breakdown: Dict[str, float]

class BaseFeeModel:
    """费率模型基类"""
    def calculate(self, price: float, qty: int, is_buy: bool) -> FeeResult:
        raise NotImplementedError

class HKFutuFeeModel(BaseFeeModel):
    """富途港股标准费率模型 (模拟)"""
    def calculate(self, price: float, qty: int, is_buy: bool) -> FeeResult:
        gross_value = price * qty
        
        # 1. 佣金: 0.03%, 最低 3 HKD
        commission = max(3.0, gross_value * 0.0003)
        
        # 2. 平台费: 固定 15 HKD (简化版)
        platform_fee = 15.0
        
        # 3. 印花税: 0.1%, 不足 1 元按 1 元计 (向上取整)
        stamp_duty = math.ceil(gross_value * 0.001)
        
        # 4. 交易费及特许费: 0.00565%, 最低 0.01
        trading_fee = max(0.01, gross_value * 0.0000565)
        
        # 5. 交收费: 0.002%, 最低 2 HKD, 最高 100 HKD
        settlement_fee = max(2.0, min(100.0, gross_value * 0.00002))
        
        # 汇总
        total_fee = commission + platform_fee + stamp_duty + trading_fee + settlement_fee
        
        breakdown = {
            "佣金": round(commission, 2),
            "平台费": round(platform_fee, 2),
            "印花税": round(stamp_duty, 2),
            "规费总计": round(trading_fee + settlement_fee, 2)
        }
        
        return FeeResult(total_fee=round(total_fee, 2), breakdown=breakdown)

class USFutuFeeModel(BaseFeeModel):
    """富途美股费率模型 (预留)"""
    def calculate(self, price: float, qty: int, is_buy: bool) -> FeeResult:
        # 美股通常按股数收费，且卖出有 SEC 规费，此处做极简模拟
        commission = max(0.99, qty * 0.0049)
        total_fee = commission
        if not is_buy:
            total_fee += max(0.01, price * qty * 0.0000278) # 模拟 SEC Fee
            
        return FeeResult(total_fee=round(total_fee, 2), breakdown={"综合佣金规费": round(total_fee, 2)})

class FeeEngine:
    """费率工厂：根据标的自动路由"""
    def __init__(self):
        self.models = {
            "HK": HKFutuFeeModel(),
            "US": USFutuFeeModel()
        }
        self.default_model = HKFutuFeeModel()

    def compute(self, symbol: str, price: float, qty: float, action_name: str) -> FeeResult:
        prefix = symbol.split(".")[0] if "." in symbol else "HK"
        model = self.models.get(prefix.upper(), self.default_model)
        is_buy = (action_name.upper() == "BUY")
        return model.calculate(price, qty, is_buy)