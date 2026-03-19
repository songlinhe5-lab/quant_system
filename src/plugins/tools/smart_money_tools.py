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

class OptionsOddsTool(BaseTool):
    """
    🎲 期权赔率工具 (Options Odds Tool)
    作用：提取美股期权链数据，计算隐含波动率(IV)，反推华尔街真金白银押注的近期涨跌幅。
    """
    @property
    def name(self) -> str: 
        return "get_options_odds"
    
    @property
    def description(self) -> str: 
        return "提取美股期权链数据，计算隐含波动率(IV)并反推华尔街真金白银押注的财报日/短期涨跌幅赔率与多空偏见。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object", 
            "properties": {
                "symbol": {
                    "type": "string", 
                    "description": "股票代码，例如 'AAPL' 或 'US.NVDA'"
                }
            }, 
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        raw_symbol = kwargs.get("symbol", "")
        yf_symbol = format_yf_symbol(raw_symbol)
        
        if not yf_symbol: 
            return "⚠️ 错误: 缺少有效的股票代码。"
            
        try:
            def fetch():
                tk = yf.Ticker(yf_symbol)
                opts = tk.options
                if not opts: 
                    return f"⚠️ 未能找到 {yf_symbol} 的期权链数据，可能该标的不支持期权交易。"
                
                # 获取最近到期日 (通常包含最高频的短期押注)
                nearest_date = opts[0]
                chain = tk.option_chain(nearest_date)
                
                # 计算 Call 和 Put 的平均隐含波动率 (IV)
                # 使用 dropna 确保计算准确性
                call_iv = chain.calls['impliedVolatility'].dropna().mean()
                put_iv = chain.puts['impliedVolatility'].dropna().mean()
                
                if np.isnan(call_iv) or np.isnan(put_iv):
                    return "⚠️ 期权链数据残缺，无法计算有效 IV。"

                avg_iv = (call_iv + put_iv) / 2
                
                # 🌟 核心算法：将年化 IV 转换为日度隐含波动率: IV / sqrt(252)
                # 15.87 是交易员常用的近似值
                daily_implied_move = (avg_iv / 15.87) * 100 
                
                bias = "Bullish Bias (Call IV > Put IV)" if call_iv > put_iv else "Bearish Bias (Put IV > Call IV)"
                
                report = f"【{yf_symbol} 期权隐含赔率诊断】\n"
                report += f"- 最近到期日: {nearest_date}\n"
                report += f"- 平均隐含波动率 (IV): {avg_iv:.2%}\n"
                report += f"- 市场预期单日波动幅: ±{daily_implied_move:.2f}%\n"
                report += f"- 聪明钱多空偏见: {bias}\n"
                report += "\n💡 [策略建议]: "
                if daily_implied_move > 5.0:
                    report += "当前期权定价显示**剧烈波动预期**（通常对应财报或重大事件）。建议对冲仓位或使用跨式策略。"
                else:
                    report += "期权定价显示市场情绪平稳。若技术面出现突破，期权买方成本较低，盈亏比较高。"
                
                return report

            return await asyncio.to_thread(fetch)
            
        except Exception as e:
            logger.error(f"OptionsOddsTool 异常: {e}")
            return f"获取期权数据失败: {str(e)}"