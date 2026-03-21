from datetime import datetime
import logging
import asyncio
import yfinance as yf
import numpy as np
from typing import Dict, Any

from src.plugins.clients.futu.futu_client import FutuClient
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
        "oo_warn_iv": "🚨 [系统断言警告] 当前加权 IV 超过 150%！这极大概率是因为近期即将发布财报或面临 FDA 审批等二元事件。绝不可将其单纯视为“机构逼空”，请谨防 IV Crush (波动率坍塌) 风险！\n",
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
        "oo_warn_iv": "🚨 [System Assertion Warning] VW-IV exceeds 150%! This is highly likely due to imminent earnings or FDA approvals. DO NOT treat this as a simple 'short squeeze'. Beware of IV Crush risk!\n",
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
    核心修复：
    1. 剔除末日期权 (0DTE) 和非流动性合约带来的 IV 数据幻觉。
    2. 引入 Volume-Weighted IV (成交量加权隐含波动率) 真实反映市场共识。
    3. 增加 IV 极值断言 (Sanity Check)，防范将财报季的正常 IV 暴涨误判为“逼空”。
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
                
                valid_calls = []
                valid_puts = []
                today = datetime.now().date()
                scanned_dates = []

                # 取最近的 4 个期权到期日进行扩大扫描
                for exp_date_str in opts[:4]:
                    exp_date = datetime.strptime(exp_date_str, "%Y-%m-%d").date()
                    dte = (exp_date - today).days

                    # 🚨 致命漏洞修复 1：物理拦截 0DTE 末日期权的流动性噪音
                    if dte < 3:
                        logger.debug(f"🛡️ [清洗拦截] 剔除 {yf_symbol} 到期日 {exp_date_str} (仅剩 {dte} 天)，防范末日期权 IV 畸变。")
                        continue
                        
                    scanned_dates.append(exp_date_str)
                    chain = tk.option_chain(exp_date_str)
                    calls = chain.calls
                    puts = chain.puts

                    # 🚨 致命漏洞修复 2：清洗无流动性的“幽灵合约”
                    if not calls.empty:
                        clean_calls = calls[(calls['volume'] > 0) & (calls['bid'] > 0) & (calls['ask'] > 0)]
                        valid_calls.append(clean_calls)

                    if not puts.empty:
                        clean_puts = puts[(puts['volume'] > 0) & (puts['bid'] > 0) & (puts['ask'] > 0)]
                        valid_puts.append(clean_puts)

                return scanned_dates, valid_calls, valid_puts

            # 将同步网络请求放入线程池
            fetch_result = await asyncio.to_thread(fetch)
            
            # 若抛出了错误字符串，直接原样返回
            if isinstance(fetch_result, str): 
                return fetch_result
                
            scanned_dates, valid_calls, valid_puts = fetch_result

            # 拦截极度荒漠的期权标的
            if not valid_calls and not valid_puts:
                return self.t["oo_err_incomplete"].format(yf_symbol=yf_symbol)

            # ========================================================
            # 🧠 核心重构：计算真金白银的 Volume-Weighted IV
            # ========================================================
            total_call_vol = 0
            total_put_vol = 0
            call_iv_sum = 0.0
            put_iv_sum = 0.0

            for df in valid_calls:
                total_call_vol += df['volume'].sum()
                call_iv_sum += (df['impliedVolatility'] * df['volume']).sum()

            for df in valid_puts:
                total_put_vol += df['volume'].sum()
                put_iv_sum += (df['impliedVolatility'] * df['volume']).sum()

            avg_call_iv = call_iv_sum / total_call_vol if total_call_vol > 0 else 0.0
            avg_put_iv = put_iv_sum / total_put_vol if total_put_vol > 0 else 0.0

            overall_total_vol = max(1, total_call_vol + total_put_vol)
            overall_iv = (call_iv_sum + put_iv_sum) / overall_total_vol

            # 🌟 核心算法：将年化 IV 转换为日度隐含波动率: IV / sqrt(252)
            # sqrt(252) 近似为 15.87
            daily_implied_move = (overall_iv / 15.87) * 100 if overall_iv > 0 else 0.0
            
            # 动态偏见判断
            bias = self.t["oo_bias_neutral"]
            if avg_call_iv > avg_put_iv * 1.1 and total_call_vol > total_put_vol * 1.2:
                bias = self.t["oo_bias_bull"]
            elif avg_put_iv > avg_call_iv * 1.1 and total_put_vol > total_call_vol * 1.2:
                bias = self.t["oo_bias_bear"]

            date_range = f"{scanned_dates[0]} 到 {scanned_dates[-1]}" if len(scanned_dates) > 1 else scanned_dates[0] if scanned_dates else "N/A"
            vol_ratio = total_call_vol / max(1, total_put_vol)

            # 组装研报
            report = self.t["oo_report_title"].format(yf_symbol=yf_symbol)
            
            # 🚨 致命漏洞修复 3：IV 极值断言保护
            if overall_iv > 1.50:
                report += self.t["oo_warn_iv"]
                
            report += self.t["oo_row_date"].format(date_range=date_range)
            report += self.t["oo_row_iv"].format(avg_iv=overall_iv)
            report += self.t["oo_row_move"].format(daily_implied_move=daily_implied_move)
            report += self.t["oo_row_vol_ratio"].format(vol_ratio=vol_ratio)
            report += self.t["oo_row_bias"].format(bias=bias)
            
            report += self.t["oo_adv_prefix"]
            if daily_implied_move > 5.0:
                report += self.t["oo_adv_high"]
            else:
                report += self.t["oo_adv_low"]
            
            return report
            
        except Exception as e:
            logger.error(f"OptionsOddsTool 异常: {e}")
            return self.t["oo_err_fail"].format(error=str(e))
        
# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS_HK = {
    "zh": {
        "hkb_desc": "【仅限港股】获取港股买卖盘第一档背后的经纪商席位名单。判断是外资投行、南下资金还是散户在主导当前的买卖力量。",
        "hkb_err_not_hk": "⚠️ 此工具仅支持港股 (HK) 市场的主力席位追踪。",
        "hkb_err_fetch": "⚠️ 经纪队列获取失败: {data}",
        "hkb_report_title": "【{symbol} 港股主力席位 (Broker Queue) 侦测】\n",
        "hkb_bid_top": "🟢 买方托盘主力 (Top Bids): {brokers}\n",
        "hkb_ask_top": "🔴 卖方压盘主力 (Top Asks): {brokers}\n",
        "hkb_analysis": "📊 盘口成分分析 (前10档):\n- 买盘 (Bid): 聪明钱 {bid_smart} 席, 散户 {bid_dumb} 席\n- 卖盘 (Ask): 聪明钱 {ask_smart} 席, 散户 {ask_dumb} 席\n",
        "hkb_adv_acc": "\n💡 [战术建议]: 买方出现密集的外资投行或南下资金，且卖方多为散户券商。这是极强的【机构吸筹】信号！可作为强有力的看涨 (BUY) 安全垫。",
        "hkb_adv_dist": "\n💡 [战术建议]: 卖方出现密集的顶级投行压盘，且买方多为散户接盘。这是典型的【机构派发】信号！极度危险，强烈建议规避或看跌 (SELL/HOLD)。",
        "hkb_adv_neutral": "\n💡 [战术建议]: 当前盘口主力席位多空博弈均衡，未见明显的单边机构操控痕迹。请结合技术面与宏观数据综合判断。"
    },
    "en": {
        "hkb_desc": "[HK Stocks Only] Retrieve the broker queue behind the level-1 bid/ask prices. Determine whether foreign banks, Southbound capital, or retail investors are dominating.",
        "hkb_err_not_hk": "⚠️ This tool only supports Broker Queue tracking for the Hong Kong (HK) market.",
        "hkb_err_fetch": "⚠️ Failed to fetch broker queue: {data}",
        "hkb_report_title": "[{symbol} HK Broker Queue Detection]\n",
        "hkb_bid_top": "🟢 Top Bid Brokers: {brokers}\n",
        "hkb_ask_top": "🔴 Top Ask Brokers: {brokers}\n",
        "hkb_analysis": "📊 Order Book Composition (Top 10):\n- Bid Queue: Smart Money {bid_smart}, Retail {bid_dumb}\n- Ask Queue: Smart Money {ask_smart}, Retail {ask_dumb}\n",
        "hkb_adv_acc": "\n💡 [Tactical Advice]: Dense foreign banks or Southbound capital on the Bid side, with retail brokers on the Ask side. Strong [Institutional Accumulation] signal! Excellent safety cushion for BUY.",
        "hkb_adv_dist": "\n💡 [Tactical Advice]: Dense top-tier banks pressing the Ask side, with retail on the Bid side. Classic [Institutional Distribution] signal! Extremely dangerous, avoid or SELL/HOLD.",
        "hkb_adv_neutral": "\n💡 [Tactical Advice]: The current broker queue shows balanced institutional forces. No obvious unilateral manipulation detected. Combine with technicals for decision making."
    }
}
        
class HKBrokerTrackingTool(BaseTool):
    """
    🇭🇰 港股主力席位追踪器 (HK Broker Queue Tracker)
    专门填补港股缺乏期权和内幕交易数据的盲区。透视买卖盘背后的真实身份。
    """
    def __init__(self, language: str = "zh"):
        self.futu_client = FutuClient()
        self.language = language if language in I18N_PROMPTS_HK else "zh"
        self.t = I18N_PROMPTS_HK[self.language]

    @property
    def name(self) -> str: return "track_hk_broker_queue"
    
    @property
    def description(self) -> str: 
        return self.t["hkb_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object", 
            "properties": {"symbol": {"type": "string", "description": "Stock symbol (e.g. HK.00700)"}}, 
            "required": ["symbol"]
        }

    async def execute(self, symbol: str, **kwargs) -> str:
        if not symbol.startswith("HK."):
            return self.t["hkb_err_not_hk"]
            
        # 请求底层富途数据
        ret, data = await asyncio.to_thread(self.futu_client.get_broker_queue, symbol)
        if ret != 0: return self.t["hkb_err_fetch"].format(data=data)
        
        ask_brokers = data.get('AskBroker', [])
        bid_brokers = data.get('BidBroker', [])
        
        # 智能钱与散户画像字典 (中英双语兜底匹配)
        smart_money_keywords = ["摩根", "高盛", "瑞银", "花旗", "美林", "中国创盈", "MORGAN", "GOLDMAN", "UBS", "CITI", "MERRILL", "J.P.", "JPMORGAN", "CREDIT SUISSE", "BARCLAYS", "巴克莱"]
        dumb_money_keywords = ["富途", "耀才", "辉立", "老虎", "FUTU", "BRIGHT SMART", "PHILLIP", "TIGER", "微牛", "WEBULL"]
        
        # 定义内部统计算法
        def analyze_queue(brokers, top_n=10):
            smart_count, dumb_count = 0, 0
            names = []
            for b in brokers[:top_n]:
                name = b.get('broker_name', '').upper()
                names.append(name)
                if any(kw in name for kw in smart_money_keywords):
                    smart_count += 1
                elif any(kw in name for kw in dumb_money_keywords):
                    dumb_count += 1
            return smart_count, dumb_count, ", ".join(names[:3]) if names else "None"
            
        # 分析买一卖一到买十卖十的队列
        bid_smart, bid_dumb, top_bids = analyze_queue(bid_brokers)
        ask_smart, ask_dumb, top_asks = analyze_queue(ask_brokers)
        
        # 组装研报
        report = self.t["hkb_report_title"].format(symbol=symbol)
        report += self.t["hkb_bid_top"].format(brokers=top_bids)
        report += self.t["hkb_ask_top"].format(brokers=top_asks)
        report += self.t["hkb_analysis"].format(bid_smart=bid_smart, bid_dumb=bid_dumb, ask_smart=ask_smart, ask_dumb=ask_dumb)
        
        # 战术研判逻辑：基于盘口成分对比
        if bid_smart >= 3 and ask_dumb >= 2 and bid_smart > ask_smart:
            report += self.t["hkb_adv_acc"]
        elif ask_smart >= 3 and bid_dumb >= 2 and ask_smart > bid_smart:
            report += self.t["hkb_adv_dist"]
        else:
            report += self.t["hkb_adv_neutral"]
            
        return report