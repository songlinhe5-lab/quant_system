import logging

logger = logging.getLogger("CoreUtils")

def format_to_yf_symbol(symbol: str) -> str:
    """
    🌍 全局统一的股票代码转换工具 (Quant Empire -> Yahoo Finance)
    将系统内部标准化的代码格式，转换为 yfinance 能够识别的后缀格式。
    
    支持的映射规则：
    - 🇺🇸 美股: US.AAPL -> AAPL
    - 🇭🇰 港股: HK.00700 -> 0700.HK, 3690 -> 3690.HK
    - 🪙 加密资产: CRYPTO.BTC -> BTC-USD
    - 🌍 宏观指数: ^VIX -> ^VIX, DX=F -> DX=F (原样透传)
    """
    if not symbol: 
        return ""
        
    s = str(symbol).upper().strip()
    
    # 1. 加密货币处理 (CRYPTO.BTC -> BTC-USD)
    if s.startswith("CRYPTO."):
        base_coin = s.split(".")[-1]
        return f"{base_coin}-USD"
        
    # 2. 港股处理 (HK.00700 -> 0700.HK)
    if s.startswith("HK."):
        code = s.split(".")[-1].lstrip('0').zfill(4)
        return f"{code}.HK"
        
    # 3. 美股处理 (US.NVDA -> NVDA)
    if s.startswith("US."):
        return s.split(".")[-1]
        
    # 4. 纯数字兜底当做港股处理 (3690 -> 3690.HK)
    if s.isdigit():
        return f"{s.zfill(4)}.HK"
        
    # 5. 其他宏观指数或特殊期货直接原样透传
    return s