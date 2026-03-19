import logging
import asyncio
import yfinance as yf
import numpy as np
from typing import Dict, Any

from src.core.agentic_tools import BaseTool

logger = logging.getLogger("SmartMoneyTools")

def format_yf_symbol(symbol: str) -> str:
    """内部辅助：将系统符号转换为 yfinance 兼容格式"""
    if not symbol: return ""
    clean = symbol.upper().replace("US.", "").replace("HK.", "")
    if symbol.startswith("HK."):
        # HK.00700 -> 0700.HK
        return f"{clean[1:]}.HK" if len(clean) == 5 else f"{clean}.HK"
    return clean

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        "oo_desc": "提取美股期权链数据，计算隐含波动率(IV)并反推华尔街真金白银押注的财报日/短期涨跌幅赔率与多空偏见。",
        "oo_param_sym": "股票代码，例如 'AAPL' 或 'US.NVDA'",
        "oo_err_no_sym": "⚠️ 错误: 缺少有效的股票代码。",
        "oo_err_no_chain": "⚠️ 未能找到 {yf_symbol} 的期权链数据，可能该标的不支持期权交易。",
        "oo_err_incomplete": "⚠️ 期权链数据残缺，无法计算有效 IV。",
        "oo_bias_bull": "Bullish Bias (看涨偏见 Call IV > Put IV)",
        "oo_bias_bear": "Bearish Bias (看跌偏见 Put IV > Call IV)",
        "oo_report_title": "【{yf_symbol} 期权隐含赔率诊断】\n",
        "oo_row_date": "- 最近到期日: {nearest_date}\n",
        "oo_row_iv": "- 平均隐含波动率 (IV): {avg_iv:.2%}\n",
        "oo_row_move": "- 市场预期单日波动幅: ±{daily_implied_move:.2f}%\n",
        "oo_row_bias": "- 聪明钱多空偏见: {bias}\n",
        "oo_adv_prefix": "\n💡 [策略建议]: ",
        "oo_adv_high": "当前期权定价显示**剧烈波动预期**（通常对应财报或重大事件）。建议对冲仓位或使用跨式策略。",
        "oo_adv_low": "期权定价显示市场情绪平稳。若技术面出现突破，期权买方成本较低，盈亏比较高。",
        "oo_err_fail": "获取期权数据失败: {error}"
    },
    "en": {
        "oo_desc": "Extract US stock options chain data, calculate Implied Volatility (IV), and reverse-engineer Wall Street's real-money bets on short-term price moves and directional bias.",
        "oo_param_sym": "Stock ticker, e.g., 'AAPL' or 'US.NVDA'",
        "oo_err_no_sym": "⚠️ Error: Missing valid stock symbol.",
        "oo_err_no_chain": "⚠️ Could not find options chain data for {yf_symbol}. The asset might not support options trading.",
        "oo_err_incomplete": "⚠️ Options chain data is incomplete, unable to calculate valid IV.",
        "oo_bias_bull": "Bullish Bias (Call IV > Put IV)",
        "oo_bias_bear": "Bearish Bias (Put IV > Call IV)",
        "oo_report_title": "[{yf_symbol} Options Implied Odds Diagnostics]\n",
        "oo_row_date": "- Nearest Expiry: {nearest_date}\n",
        "oo_row_iv": "- Avg Implied Volatility (IV): {avg_iv:.2%}\n",
        "oo_row_move": "- Market Implied Daily Move: ±{daily_implied_move:.2f}%\n",
        "oo_row_bias": "- Smart Money Bias: {bias}\n",
        "oo_adv_prefix": "\n💡 [Strategy Advice]: ",
        "oo_adv_high": "Current options pricing indicates **expectations of severe volatility** (usually corresponding to earnings or major events). Consider hedging positions or using straddle strategies.",
        "oo_adv_low": "Options pricing indicates stable market sentiment. If a technical breakout occurs, options buyer costs are relatively low, offering a high risk-reward ratio.",
        "oo_err_fail": "Failed to fetch options data: {error}"
    }
}

# ==========================================
# 🎲 期权赔率工具
# ==========================================
class OptionsOddsTool(BaseTool):
    """
    🎲 期权赔率工具 (Options Odds Tool)
    作用：提取美股期权链数据，计算隐含波动率(IV)，反推华尔街真金白银押注的近期涨跌幅。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: 
        return "get_options_odds"
    
    @property
    def description(self) -> str: 
        return self.t["oo_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object", 
            "properties": {
                "symbol": {
                    "type": "string", 
                    "description": self.t["oo_param_sym"]
                }
            }, 
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        raw_symbol = kwargs.get("symbol", "")
        yf_symbol = format_yf_symbol(raw_symbol)
        
        if not yf_symbol: 
            return self.t["oo_err_no_sym"]
            
        try:
            def fetch():
                tk = yf.Ticker(yf_symbol)
                opts = tk.options
                if not opts: 
                    return self.t["oo_err_no_chain"].format(yf_symbol=yf_symbol)
                
                # 获取最近到期日 (通常包含最高频的短期押注)
                nearest_date = opts[0]
                chain = tk.option_chain(nearest_date)
                
                # 计算 Call 和 Put 的平均隐含波动率 (IV)
                # 使用 dropna 确保计算准确性
                call_iv = chain.calls['impliedVolatility'].dropna().mean()
                put_iv = chain.puts['impliedVolatility'].dropna().mean()
                
                if np.isnan(call_iv) or np.isnan(put_iv):
                    return self.t["oo_err_incomplete"]

                avg_iv = (call_iv + put_iv) / 2
                
                # 🌟 核心算法：将年化 IV 转换为日度隐含波动率: IV / sqrt(252)
                # 15.87 是交易员常用的近似值
                daily_implied_move = (avg_iv / 15.87) * 100 
                
                bias = self.t["oo_bias_bull"] if call_iv > put_iv else self.t["oo_bias_bear"]
                
                report = self.t["oo_report_title"].format(yf_symbol=yf_symbol)
                report += self.t["oo_row_date"].format(nearest_date=nearest_date)
                report += self.t["oo_row_iv"].format(avg_iv=avg_iv)
                report += self.t["oo_row_move"].format(daily_implied_move=daily_implied_move)
                report += self.t["oo_row_bias"].format(bias=bias)
                
                report += self.t["oo_adv_prefix"]
                if daily_implied_move > 5.0:
                    report += self.t["oo_adv_high"]
                else:
                    report += self.t["oo_adv_low"]
                
                return report

            return await asyncio.to_thread(fetch)
            
        except Exception as e:
            logger.error(f"OptionsOddsTool 异常: {e}")
            return self.t["oo_err_fail"].format(error=str(e))