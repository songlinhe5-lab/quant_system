import logging

logger = logging.getLogger("PortfolioAllocator")

class KellyAllocator:
    """
    🏦 基于凯利公式的全局资金调度器 (Phase 3)
    公式: f* = p - (q / b)
    p: 胜率 (大模型输出的 confidence / 100)
    q: 败率 (1 - p)
    b: 赔率 (系统动态风控锁定的预期盈亏比，默认 1.5R)
    """
    def __init__(self, default_win_loss_ratio: float = 1.5, max_position_weight: float = 0.25, use_half_kelly: bool = True):
        self.b = default_win_loss_ratio  
        self.max_weight = max_position_weight
        self.use_half_kelly = use_half_kelly

    def calculate_shares(self, symbol: str, confidence: float, current_price: float, total_assets: float, lot_size: int = 100) -> int:
        if total_assets <= 0 or current_price <= 0:
            return 0
            
        # p 为胜率估算 (严谨起见，置信度须大于 50% 才有资格走凯利)
        if confidence < 50.0:
            logger.warning(f"🛡️ [资金调度拦截] {symbol} 置信度 {confidence}% 过低，凯利批核被拒 (数量归零)。")
            return 0
            
        p = confidence / 100.0
        q = 1.0 - p
        
        # 凯利公式: f* = p - (q / b)
        kelly_pct = p - (q / self.b)
        
        if kelly_pct <= 0:
            logger.info(f"⚖️ [Kelly 调度] {symbol} 期望收益为负，建议仓位为 0。")
            return 0
            
        # 采用【半凯利】求稳，防止黑天鹅极值回撤
        target_pct = kelly_pct / 2.0 if self.use_half_kelly else kelly_pct
        
        # 限制单股最大仓位上限 (例如绝对不允许单吊超过总资产 25%)
        final_pct = min(target_pct, self.max_weight)
        
        # 折算真实股数并对齐手数
        target_value = total_assets * final_pct
        raw_shares = target_value / current_price
        aligned_shares = int(raw_shares // lot_size) * lot_size
        
        logger.info(
            f"⚖️ [Kelly 调度] {symbol} | 置信率 {confidence}% | "
            f"最优配比: {final_pct*100:.1f}% | 批核拨款: ${target_value:,.2f} ➔ 换算股数: {aligned_shares}"
        )
        return aligned_shares