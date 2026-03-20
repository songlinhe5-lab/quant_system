from typing import Dict, Any, Tuple

class DynamicThresholdCalculator:
    """
    🎛️ 动态风控与阈值器 (Dynamic Threshold Calculator)
    职责:
    基于宏观气候 (Regime)、微观波动率、购买力等因子，纯粹负责输出拦截阈值标准。
    """
    
    @staticmethod
    def calculate(action: str, symbol: str, features: Dict[str, Any], macro_regime: str, portfolio: Any) -> Tuple[float, str]:
        base_threshold = 70.0
        threshold = base_threshold
        reasons = [f"基准({base_threshold}%)"]
        
        # --- 因子 1: 宏观气候基准 ---
        if macro_regime == "BULL_TREND":
            if action == "BUY":
                threshold = 60.0
                reasons.append("牛市做多(降至60%)")
            else:
                threshold = 85.0
                reasons.append("牛市做空(升至85%)")
        elif macro_regime == "BEAR_CRASH":
            if action == "BUY":
                threshold = 85.0
                reasons.append("熊市做多(升至85%)")
            else:
                threshold = 60.0
                reasons.append("熊市做空(降至60%)")
        else:
            reasons.append(f"震荡/混沌态(维持{base_threshold}%)")
            
        # --- 因子 2: 微观波动率惩罚 ---
        volatility = features.get("Volatility_10_Pct", 0.0) 
        if volatility > 5.0:
            threshold += 5.0
            reasons.append(f"高波动惩罚(+5%)")
            
        # --- 因子 3: 突发催化剂奖励 ---
        has_news = bool(features.get("Latest_News"))
        if has_news:
            threshold -= 5.0
            reasons.append("突发新闻奖励(-5%)")
            
        # --- 因子 4: 账户健康度防御 ---
        if portfolio:
            total_assets = getattr(portfolio, "global_total_assets", 1.0)
            buying_power = getattr(portfolio, "global_buying_power", 1.0)
            if total_assets > 0 and (buying_power / total_assets) < 0.2:
                threshold += 5.0
                reasons.append("购买力告急防御(+5%)")
                
        # --- 终极边界约束 (Clamp) ---
        final_threshold = max(50.0, min(threshold, 95.0))
        if final_threshold != threshold:
            reasons.append(f"边界约束({threshold}%->{final_threshold}%)")
            
        return final_threshold, " | ".join(reasons)