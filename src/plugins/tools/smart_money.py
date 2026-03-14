import logging
import asyncio
import yfinance as yf
from typing import Dict, Any
from src.core.agentic_tools import BaseTool

logger = logging.getLogger("SmartMoneyTools")

class OptionsOddsTool(BaseTool):
    @property
    def name(self) -> str: return "get_options_odds"
    
    @property
    def description(self) -> str: 
        return "提取美股期权链数据，计算隐含波动率(IV)，反推华尔街真金白银押注的近期涨跌幅(跨式期权隐含波动)。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}

    async def execute(self, **kwargs) -> Any:
        symbol = kwargs.get("symbol", "").replace("US.", "")
        try:
            def fetch():
                tk = yf.Ticker(symbol)
                opts = tk.options
                if not opts: return {"error": "无期权链数据"}
                
                nearest_date = opts[0] # 最近的到期日
                chain = tk.option_chain(nearest_date)
                
                # 计算 Call 和 Put 的平均隐含波动率 (IV)
                call_iv = chain.calls['impliedVolatility'].mean()
                put_iv = chain.puts['impliedVolatility'].mean()
                avg_iv = (call_iv + put_iv) / 2
                
                # 粗略计算市场预期的日度波动率: IV / sqrt(252)
                daily_implied_move = (avg_iv / 15.87) * 100 
                
                return {
                    "expiration_date": nearest_date,
                    "avg_implied_volatility": round(avg_iv, 4),
                    "daily_implied_move_pct": round(daily_implied_move, 2),
                    "smart_money_bias": "Bullish Bias (Call IV higher)" if call_iv > put_iv else "Bearish Bias (Put IV higher)"
                }
            return await asyncio.to_thread(fetch)
        except Exception as e:
            return {"error": str(e)}

class InsiderTradingTool(BaseTool):
    @property
    def name(self) -> str: return "get_insider_trades"
    
    @property
    def description(self) -> str: 
        return "追踪公司高管、董事近期的内部交易记录 (SEC Form 4)。判断内部人是在套现还是抄底。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}

    async def execute(self, **kwargs) -> Any:
        symbol = kwargs.get("symbol", "").replace("US.", "")
        try:
            tk = yf.Ticker(symbol)
            insider = tk.insider_transactions
            if insider is None or insider.empty:
                return {"status": "近期无高管交易记录"}
                
            # 取最近 5 笔交易
            recent_trades = insider.head(5)[['Insider Purchases', 'Shares', 'Value']]
            # 简单汇总情绪
            net_shares = recent_trades['Shares'].sum() if 'Shares' in recent_trades else 0
            
            summary = recent_trades.to_dict('records')
            return {
                "recent_trades": summary,
                "net_activity": "Accumulation (净买入)" if net_shares > 0 else "Distribution (净抛售)",
            }
        except Exception as e:
            return {"error": str(e)}