import logging
import asyncio
import yfinance as yf
from typing import Dict, Any

from futu import RET_OK
from src.core.agentic_tools import BaseTool
from src.plugins.clients.futu.futu_client import FutuClient

logger = logging.getLogger("AlphaTools")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # ShortSqueezeScannerTool
        "sss_desc": "获取股票的做空数据指标（做空比例、回补天数）。当发现成交量异常激增但缺乏利好新闻时，使用此工具判断是否发生了做空踩踏（逼空/Short Squeeze）。",
        "sss_param_sym": "股票代码，例如 'AAPL', 'NVDA', 'TSLA'",
        "sss_report_title": "【{clean_symbol} 做空结构与逼空诊断报告】\n",
        "sss_pct_float": "- 占流通股做空比例 (Short % of Float): {short_pct_str}\n",
        "sss_dtc": "- 空头回补天数 (Days to Cover / Short Ratio): {short_ratio} 天\n",
        "sss_shares": "- 绝对做空股数: {shares_short} 股\n",
        "sss_advice_prefix": "\n💡 [诊断建议]: ",
        "sss_advice_high": "做空比例超过 15% 且回补天数大于 3 天。如果当前伴随成交量激增和价格上涨，极大概率正在发生典型的 **空头踩踏逼空 (Short Squeeze)**。建议顺势做多（BUY）。",
        "sss_advice_low": "做空比例极低 (<5%)。当前的上涨属于真实的买盘驱动，非空头平仓所致。",
        "sss_advice_normal": "做空数据处于正常水平，无明显的逼空 (Short Squeeze) 风险或机会。",

        # OrderBookImbalanceTool
        "obi_desc": "获取股票实时的 LV2 十档买卖盘数据，分析多空挂单的资金失衡情况。当准备抄底或追高时，调用此工具扫描是否存在天量压盘或托单，以防范流动性陷阱和滑点摩擦。",
        "obi_param_sym": "股票代码，例如 'US.AAPL', 'HK.00700'",
        "obi_err_unconnected": "⚠️ [系统警报]: 富途底层物理通道未连接，无法获取 {symbol} 的微观盘口数据。建议降低交易置信度或暂缓建仓。",
        "obi_err_fetch": "⚠️ 盘口获取失败: {data}",
        "obi_err_no_liq": "⚠️ {symbol} 当前盘口无流动性挂单，可能处于非交易时段或停牌。",
        "obi_report_title": "【{symbol} 微观交易结构与 LV2 盘口诊断】\n",
        "obi_ask_vol": "- 十档卖盘总压单 (Ask Volume): {total_ask_volume} 股\n",
        "obi_bid_vol": "- 十档买盘总托单 (Bid Volume): {total_bid_volume} 股\n",
        "obi_imb_ratio": "- 资金失衡率 (Imbalance Ratio): {imbalance_ratio} (区间[-1, 1])\n",
        "obi_advice_prefix": "\n💡 [指令与建议]: ",
        "obi_advice_ask": "🔴 上方存在 **天量卖单压盘**（失衡率极高）。若技术面提示超卖，大概率为『诱多接飞刀』陷阱。强烈建议【取消买入】或【推迟建仓】。",
        "obi_advice_bid": "🟢 下方存在 **巨量买单托盘**。资金承接力极强，若正在执行突破追多策略，此盘口结构提供了强有力的安全垫，建议【确认买入】。",
        "obi_advice_neutral": "⚪ 盘口多空力量相对均衡，无明显的微观结构操控迹象。请继续依赖宏观和技术面指标做出决策。",
        "obi_err_exception": "⚠️ 盘口探测器发生异常，无法提供微观结构参考。"
    },
    "en": {
        # ShortSqueezeScannerTool
        "sss_desc": "Retrieve short interest metrics (Short % of Float, Days to Cover). Use this tool to verify if a short squeeze is occurring when there is an abnormal volume surge without fundamental news.",
        "sss_param_sym": "Stock ticker, e.g., 'AAPL', 'NVDA', 'TSLA'",
        "sss_report_title": "[{clean_symbol} Short Structure & Squeeze Diagnostic Report]\n",
        "sss_pct_float": "- Short % of Float: {short_pct_str}\n",
        "sss_dtc": "- Days to Cover (Short Ratio): {short_ratio} days\n",
        "sss_shares": "- Absolute Shares Short: {shares_short} shares\n",
        "sss_advice_prefix": "\n💡 [Diagnostic Advice]: ",
        "sss_advice_high": "Short % of Float > 15% and Days to Cover > 3. If accompanied by a volume surge and price increase, it's highly likely a classic **Short Squeeze** is occurring. Strongly consider a momentum BUY.",
        "sss_advice_low": "Short interest is extremely low (<5%). Any current rally is driven by genuine buying pressure, not short covering.",
        "sss_advice_normal": "Short interest metrics are at normal levels. No obvious Short Squeeze risks or opportunities.",

        # OrderBookImbalanceTool
        "obi_desc": "Fetch real-time LV2 10-level order book data and analyze capital imbalance. When preparing to buy the dip or chase a breakout, use this tool to scan for massive ask walls or bid supports to prevent liquidity traps and slippage.",
        "obi_param_sym": "Stock ticker, e.g., 'US.AAPL', 'HK.00700'",
        "obi_err_unconnected": "⚠️ [System Alert]: Futu physical channel is disconnected. Cannot retrieve microstructure order book for {symbol}. Suggest lowering trading confidence or delaying entry.",
        "obi_err_fetch": "⚠️ Failed to fetch order book: {data}",
        "obi_err_no_liq": "⚠️ No liquidity or resting orders for {symbol}. Market might be closed or halted.",
        "obi_report_title": "[{symbol} Microstructure & LV2 Order Book Diagnostics]\n",
        "obi_ask_vol": "- 10-Level Ask Volume: {total_ask_volume} shares\n",
        "obi_bid_vol": "- 10-Level Bid Volume: {total_bid_volume} shares\n",
        "obi_imb_ratio": "- Imbalance Ratio: {imbalance_ratio} (Range [-1, 1])\n",
        "obi_advice_prefix": "\n💡 [Directive & Advice]: ",
        "obi_advice_ask": "🔴 MASSIVE Ask wall detected above (extreme imbalance). If technicals suggest oversold, it's highly likely a 'bull trap'. Strongly recommend [CANCEL BUY] or [DELAY ENTRY].",
        "obi_advice_bid": "🟢 MASSIVE Bid support detected below. Extreme buying support. If executing a breakout strategy, this provides a strong safety cushion. Recommend [CONFIRM BUY].",
        "obi_advice_neutral": "⚪ Order book multi-short forces are relatively balanced. No obvious signs of microstructure manipulation. Rely on macro and technical indicators for decision making.",
        "obi_err_exception": "⚠️ Order book scanner exception, unable to provide microstructure reference."
    }
}

# ==========================================
# 🩳 散户逼空扫描仪
# ==========================================
class ShortSqueezeScannerTool(BaseTool):
    """
    🩳 散户逼空扫描仪 (Short Squeeze Scanner)
    作用：探测标的做空比例与回补天数。
    核心修复：加入 Borrow_Fee (融券费率) 约束。低费率代表空头无平仓压力。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str:
        return "get_short_squeeze_metrics"
    
    @property
    def description(self) -> str:
        return self.t["sss_desc"]
    
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": self.t["sss_param_sym"]
                }
            },
            "required": ["symbol"]
        }

    async def execute(self, symbol: str, **kwargs) -> str:
        clean_symbol = symbol.replace("US.", "").replace("HK.", "")
        if clean_symbol.isdigit():
            clean_symbol = f"{clean_symbol}.HK"

        logger.info(f"🔍 [Tool] 发起网络请求提取做空指标: {clean_symbol}")
        
        try:
            def fetch():
                ticker = yf.Ticker(clean_symbol)
                return ticker.info
                
            info = await asyncio.to_thread(fetch)
            
            short_pct_float = info.get('shortPercentOfFloat', 0.0)
            short_ratio = info.get('shortRatio', 0.0)
            shares_short = info.get('sharesShort', 0)
            
            
            # 🌟 核心修复：引入融券费率 (Borrow Fee Rate)，缺失则使用默认低费率代替
            borrow_fee = info.get('shortFeeRate', 0.0029) 
            
            short_pct_str = f"{short_pct_float * 100:.2f}%" if short_pct_float else "N/A"
            borrow_fee_str = f"{borrow_fee * 100:.2f}%"
            
            # 构建诊断报告
            report = self.t["sss_report_title"].format(clean_symbol=clean_symbol)
            report += self.t["sss_pct_float"].format(short_pct_str=short_pct_str)
            report += self.t["sss_dtc"].format(short_ratio=short_ratio)
            report += self.t["sss_shares"].format(shares_short=f"{shares_short:,}")
                        # 注入费率展示
            if self.language == "zh":
                report += f"- 年化融券费率 (Borrow Fee): {borrow_fee_str}\n"
            else:
                report += f"- Annualized Borrow Fee: {borrow_fee_str}\n"
            
            # 🌟 三维门控布尔逻辑判定 (Boolean Gate)
            if short_pct_float and short_pct_float > 0.15 and short_ratio > 3 and borrow_fee > 0.10:
                report += self.t["sss_advice_high"]
            elif short_pct_float and short_pct_float > 0.15 and borrow_fee < 0.02:
                # 逼空幻觉拦截！
                if self.language == "zh":
                    report += "🔴 【逼空幻觉警告】！虽然做空比例高达 15% 以上，但融券费率极低 (<2%)！空头资金成本近乎为零，毫无强制平仓压力。这代表大机构在长期看跌，切勿当成逼空抄底！"
                else:
                    report += "🔴 [SQUEEZE ILLUSION WARNING] High short float (>15%), but extremely low borrow fee (<2%)! Shorts have near-zero margin pressure. This indicates firm institutional bearishness. Do NOT buy the dip expecting a squeeze!"
            elif short_pct_float and short_pct_float < 0.05:
                report += self.t["sss_advice_low"]
            else:
                report += self.t["sss_advice_normal"]
                
            return report
        except Exception as e:
            logger.error(f"💥 [Tool] 获取做空数据崩溃: {e}")
            return f"Error: {str(e)}"


# ==========================================
# ⚖️ 盘口失衡探测器
# ==========================================
class OrderBookImbalanceTool(BaseTool):
    """
    ⚖️ 盘口失衡探测器 (Order Book Imbalance Tool)
    作用：探测标的 LV2 订单簿资金失衡率。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]
        # 直接获取富途单例门面
        self.futu_client = FutuClient()

    @property
    def name(self) -> str:
        return "get_order_book_imbalance"
    
    @property
    def description(self) -> str:
        return self.t["obi_desc"]
    
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": self.t["obi_param_sym"]
                }
            },
            "required": ["symbol"]
        }

    async def execute(self, symbol: str, **kwargs) -> str:
        logger.info(f"🔍 [Tool] 发起网络请求提取 LV2 盘口深度: {symbol}")
        
        if not getattr(self.futu_client, 'is_connected', False):
            return self.t["obi_err_unconnected"].format(symbol=symbol)

        try:
            ret, data = await asyncio.to_thread(
                self.futu_client.get_order_book, symbol, num=10
            )
            
            if ret != RET_OK:
                return self.t["obi_err_fetch"].format(data=data)
                
            ask_list = data.get('Ask', [])
            bid_list = data.get('Bid', [])
            
            total_ask_volume = sum([item[1] for item in ask_list])
            total_bid_volume = sum([item[1] for item in bid_list])
            
            if total_ask_volume == 0 and total_bid_volume == 0:
                return self.t["obi_err_no_liq"].format(symbol=symbol)

            total_volume = total_ask_volume + total_bid_volume
            imbalance_ratio = (total_ask_volume - total_bid_volume) / total_volume

            # 构建诊断报告
            report = self.t["obi_report_title"].format(symbol=symbol)
            report += self.t["obi_ask_vol"].format(total_ask_volume=f"{total_ask_volume:,}")
            report += self.t["obi_bid_vol"].format(total_bid_volume=f"{total_bid_volume:,}")
            report += self.t["obi_imb_ratio"].format(imbalance_ratio=f"{imbalance_ratio:+.2f}")
            
            report += self.t["obi_advice_prefix"]
            if imbalance_ratio > 0.6:
                report += self.t["obi_advice_ask"]
            elif imbalance_ratio < -0.6:
                report += self.t["obi_advice_bid"]
            else:
                report += self.t["obi_advice_neutral"]
                
            return report

        except Exception as e:
            logger.error(f"💥 [Tool] 获取盘口数据崩溃: {e}")
            return self.t["obi_err_exception"]