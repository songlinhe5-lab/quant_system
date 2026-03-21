import os
import glob
import logging
import asyncio
import pandas as pd
from typing import Dict, Any, List, cast
import yfinance as yf
# 🌟 引入刚写好的法证级数据清洗引擎
from src.plugins.analytics.insider_data_cleaner import InsiderTradingCleaner

# 延迟导入，防止未安装库导致整个模块崩溃
try:
    import fitz  # PyMuPDF
    HAS_FITZ = True
except ImportError:
    HAS_FITZ = False

from src.core.agentic_tools import BaseTool

logger = logging.getLogger("ResearchTools")

def format_yf_symbol(symbol: str) -> str:
    """
    将系统内部代码格式(HK.00700 / US.AAPL / 700) 
    统一转换为 yfinance 识别格式 (0700.HK / AAPL)
    """
    if not symbol: return ""
    s = str(symbol).upper().strip()
    if s.startswith("HK."):
        # HK.00700 -> 0700.HK
        code = s.split(".")[-1].lstrip('0').zfill(4)
        return f"{code}.HK"
    if s.startswith("US."):
        # US.AAPL -> AAPL
        return s.split(".")[-1]
    # 处理纯数字场景 (3690 -> 3690.HK)
    if s.isdigit():
        return f"{s.zfill(4)}.HK"
    return s

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # LocalResearchTool
        "lr_desc": "读取并解析本地系统中关于特定股票的投行深度研报 (支持 PDF, TXT, MD 格式)。用于获取基本面长线定调。",
        "lr_param_sym": "股票代码, 如 AAPL",
        "lr_err_no_dir": "⚪ 未找到 {symbol} 的本地研报目录 ({base_dir})。请跳过本地研报检索。",
        "lr_txt_prefix": "📄 文本研报",
        "lr_pdf_prefix": "📑 PDF研报",
        "lr_err_no_content": "⚪ 目录存在，但未能成功解析任何研报内容。",
        "lr_success_title": "【{symbol} 本地研报摘要】\n\n",
        
        # EarningsConsensusTool
        "ec_desc": "获取华尔街对公司最近一次财报的 EPS 和营收预期差 (Beat/Miss)，判断业绩是否超预期。",
        "ec_err_no_recent": "⚪ 暂无 {symbol} 的近期财报预期差数据。",
        "ec_beat": "🟢 BEAT (业绩超预期)",
        "ec_miss": "🔴 MISS (业绩不及预期)",
        "ec_report": "【{symbol} 最近一期财报业绩 (公布日: {report_date})】\n- 华尔街预期 EPS: {est_eps}\n- 实际交付 EPS: {act_eps}\n- 预期差 (Surprise): {surprise_str}\n- 机构定调: {conclusion}\n",
        "ec_err_fail": "获取财报预期失败: {error}",

        # InsiderTradingTool
        "it_desc": "追踪公司高管、董事近期的内部公开市场交易记录 (SEC Form 4)。判断内部人是在套现还是抄底。",
        "it_err_no_sym": "⚠️ 缺少股票代码",
        "it_route_block": "⚪ [系统拦截与动态路由] 暂无法通过原生 API 获取非美股 ({symbol}) 的结构化内幕交易数据。\n💡 [智能体最高指令]: 请你立即调用 `search_web_narrative` 工具，并严格使用查询词: \"{search_kw}\" ，来间接查探近期是否有关于该股票高管抛售或大举抄底的新闻报道。\n如果搜索后依然没有相关情报，再跳过此维度。",
        "it_search_kw": "{clean_symbol} 高管 增持 减持 内部交易 最新消息",
        "it_err_no_record": "⚪ 近期无 {clean_symbol} 的高管公开交易记录。",
        "it_net_acc": "🟢 总体处于 Accumulation (净买入/抄底)",
        "it_net_dist": "🔴 总体处于 Distribution (净抛售/套现)",
        "it_report_title": "【{clean_symbol} 近期高管内幕交易追踪】\n整体趋势定调: {net_activity}\n\n交易明细：\n",
        "it_act_buy": "买入",
        "it_act_sell": "卖出",
        "it_act_opt": "行权",
        "it_role_exec": "高管: {name}",
        "it_amt": "数量: {shares} 股 | 价值: ${value}",
        "it_advice": "\n💡 [战术建议]: 重点关注真金白银买入。如果内部人在暴跌后大举买入，通常是强烈的见底护盘信号。",
        "it_err_404": "⚪ [数据缺失] 数据源中未找到 {clean_symbol} 的内幕交易数据。",
        "it_err_fail": "获取内幕交易失败: {error}"
    },
    "en": {
        # LocalResearchTool
        "lr_desc": "Read and parse local deep-dive investment bank research reports (PDF, TXT, MD) for a specific stock. Used for long-term fundamental analysis.",
        "lr_param_sym": "Stock ticker, e.g., AAPL",
        "lr_err_no_dir": "⚪ Local research directory not found for {symbol} ({base_dir}). Please skip local research retrieval.",
        "lr_txt_prefix": "📄 Text Report",
        "lr_pdf_prefix": "📑 PDF Report",
        "lr_err_no_content": "⚪ Directory exists, but failed to parse any report content.",
        "lr_success_title": "[{symbol} Local Research Summary]\n\n",
        
        # EarningsConsensusTool
        "ec_desc": "Retrieve Wall Street consensus vs actual EPS and revenue (Beat/Miss) for the most recent earnings report to determine if results exceeded expectations.",
        "ec_err_no_recent": "⚪ No recent earnings surprise data available for {symbol}.",
        "ec_beat": "🟢 BEAT (Exceeded Expectations)",
        "ec_miss": "🔴 MISS (Below Expectations)",
        "ec_report": "[{symbol} Most Recent Earnings (Date: {report_date})]\n- WS Estimate EPS: {est_eps}\n- Actual EPS: {act_eps}\n- Surprise: {surprise_str}\n- Institutional Tone: {conclusion}\n",
        "ec_err_fail": "Failed to get earnings consensus: {error}",

        # InsiderTradingTool
        "it_desc": "Track recent open market insider trading records (SEC Form 4) by executives and directors. Used to determine if insiders are cashing out or buying the dip.",
        "it_err_no_sym": "⚠️ Missing stock symbol",
        "it_route_block": "⚪ [System Interception & Dynamic Routing] Cannot retrieve structured insider trading data for non-US stocks ({symbol}) via native API.\n💡 [Highest Agent Directive]: You must immediately call the `search_web_narrative` tool and strictly use the exact query: \"{search_kw}\" to indirectly investigate recent news regarding insider dumping or heavy buying for this stock.\nIf no relevant intelligence is found after searching, skip this dimension.",
        "it_search_kw": "{clean_symbol} insider trading buying selling latest news",
        "it_err_no_record": "⚪ No recent public insider trading records found for {clean_symbol}.",
        "it_net_acc": "🟢 Overall Accumulation (Net Buying / Dip Buying)",
        "it_net_dist": "🔴 Overall Distribution (Net Selling / Cashing Out)",
        "it_report_title": "[{clean_symbol} Recent Insider Trading Tracking]\nOverall Trend: {net_activity}\n\nTransaction Details:\n",
        "it_act_buy": "BUY",
        "it_act_sell": "SELL",
        "it_act_opt": "EXERCISE",
        "it_role_exec": "Insider: {name}",
        "it_amt": "Shares: {shares} | Value: ${value}",
        "it_advice": "\n💡 [Tactical Advice]: Focus on real-money buys. Heavy insider buying after a crash is usually a strong signal of a bottom.",
        "it_err_404": "⚪ [Data Missing] No insider trading data found in the source for {clean_symbol}.",
        "it_err_fail": "Failed to fetch insider trading: {error}"
    }
}

# ==========================================
# 📚 本地深度研报读取器
# ==========================================
class LocalResearchTool(BaseTool):
    """读取并解析本地 PDF/TXT 投研报告"""
    
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]
        
    @property
    def name(self) -> str: return "read_local_research"
    
    @property
    def description(self) -> str: 
        return self.t["lr_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {"symbol": {"type": "string", "description": self.t["lr_param_sym"]}},
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        symbol = format_yf_symbol(kwargs.get("symbol", ""))
        base_dir = f"data/research_reports/{symbol}"
        if not os.path.exists(base_dir):
            return self.t["lr_err_no_dir"].format(symbol=symbol, base_dir=base_dir)
            
        reports_summary = []
        files = glob.glob(f"{base_dir}/*")
        
        for file_path in files[:3]: # 最多读取前 3 篇，防止上下文超载
            ext = file_path.split('.')[-1].lower()
            try:
                if ext in ['txt', 'md']:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        content = f.read()[:2000] # 截取前 2000 字
                        reports_summary.append(f"{self.t['lr_txt_prefix']} [{os.path.basename(file_path)}]:\n{content}...")
                elif ext == 'pdf':
                    if not HAS_FITZ:
                        continue
                    doc = fitz.open(file_path)
                    text = ""
                    for i in range(min(3, doc.page_count)):
                        page = doc.load_page(i)
                        page_text = page.get_text()
                        if isinstance(page_text, str):
                            text += page_text
                        else:
                            text += str(page_text)
                    reports_summary.append(f"{self.t['lr_pdf_prefix']} [{os.path.basename(file_path)}]:\n{text[:2000]}...")
            except Exception as e:
                logger.error(f"解析文件 {file_path} 失败: {e}")
                
        if not reports_summary:
            return self.t["lr_err_no_content"]
        return self.t["lr_success_title"].format(symbol=symbol) + "\n\n---\n\n".join(reports_summary)

# ==========================================
# 📊 财报预期差分析器
# ==========================================
class EarningsConsensusTool(BaseTool):
    """提取公司财报的预期差 (Surprise)"""
    
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: return "get_earnings_consensus"
    
    @property
    def description(self) -> str: 
        return self.t["ec_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}

    async def execute(self, **kwargs) -> Any:
        symbol = kwargs.get("symbol", "")
        yf_symbol = format_yf_symbol(symbol)
        try:
            def fetch():
                tk = yf.Ticker(yf_symbol)
                earnings_dates = tk.earnings_dates
                if earnings_dates is None or earnings_dates.empty:
                    return None
                    
                # 获取最近一次已发布的财报
                past_earnings = earnings_dates[earnings_dates.index < pd.Timestamp.now(tz='UTC')].head(1)
                if past_earnings.empty:
                    return None
                return past_earnings
                
            past_earnings = await asyncio.to_thread(fetch)
            if past_earnings is None:
                return self.t["ec_err_no_recent"].format(symbol=symbol)
                
            est_eps = past_earnings['EPS Estimate'].iloc[0]
            act_eps = past_earnings['Reported EPS'].iloc[0]
            surprise = past_earnings['Surprise(%)'].iloc[0]
            
            report_date = str(past_earnings.index[0].date())
            conclusion = self.t["ec_beat"] if act_eps > est_eps else self.t["ec_miss"]
            surprise_str = f"{round(surprise * 100, 2)}%" if pd.notna(surprise) else "N/A"
            
            return self.t["ec_report"].format(
                symbol=symbol, report_date=report_date, est_eps=est_eps, 
                act_eps=act_eps, surprise_str=surprise_str, conclusion=conclusion
            )
            
        except Exception as e:
            logger.error(f"EarningsConsensusTool 异常: {e}")
            return self.t["ec_err_fail"].format(error=str(e))

# ==========================================
# 🕵️ 高管内幕交易追踪器
# ==========================================
class InsiderTradingTool(BaseTool):
    """追踪内部高管真金白银的买卖"""

    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: return "get_insider_trades"
    
    @property
    def description(self) -> str: 
        return self.t["it_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}

    async def execute(self, **kwargs) -> Any:
        symbol = kwargs.get("symbol", "").upper()
        if not symbol: 
            return self.t["it_err_no_sym"]

        clean_symbol = symbol.replace("US.", "")

        # 🌟 工具链式路由引导 (Tool Chaining Routing)
        if "HK." in symbol or ".HK" in symbol or any(char.isdigit() for char in symbol):
            logger.info(f"🛡️ [内务拦截] 自动阻断港股 {symbol} 内幕查询，并向 AI 下发搜索路由指令。")
            search_kw = self.t["it_search_kw"].format(clean_symbol=clean_symbol)
            return self.t["it_route_block"].format(symbol=symbol, search_kw=search_kw)
            
        try:
            def fetch():
                tk = yf.Ticker(clean_symbol)
                insider = tk.insider_transactions
                if insider is None or insider.empty:
                    return None
                # 🌟 重要修改：不再仅仅取 head(5)，而是重置索引并转换为字典列表，给清洗引擎使用
                return insider.reset_index().to_dict('records')
                
            data = await asyncio.to_thread(fetch)
            if data is None:
                return self.t["it_err_no_record"].format(clean_symbol=clean_symbol)
            
            # 🌟 调用法证级清洗引擎进行排雷过滤
            clean_stats = InsiderTradingCleaner.parse_and_clean(cast(List[Dict[str, Any]], data))
            
            # 提取清洗后的净流向
            net_flow = clean_stats["net_insider_flow_usd"]
                
            if net_flow > 0:
                net_activity = self.t["it_net_acc"]
            elif net_flow < 0:
                net_activity = self.t["it_net_dist"]
            else:
                net_activity = "⚪ 中性 (NEUTRAL)" if self.language == "zh" else "⚪ NEUTRAL"
            
            # 拼装给大模型的干净战报
            report = self.t["it_report_title"].format(clean_symbol=clean_symbol, net_activity=net_activity)
            
            if self.language == "zh":
                report += f"- 真金白银买入 (Code P): {clean_stats['buy_count']} 笔 | 总计: ${clean_stats['total_buy_value_usd']:,.0f}\n"
                report += f"- 公开市场抛售 (Code S, 10b5-1已折算): {clean_stats['sell_count']} 笔 | 总计: ${clean_stats['total_sell_value_usd']:,.0f}\n"
                report += f"- 最终净现金流 (Net Flow): ${net_flow:,.0f} ({clean_stats['insider_signal']})\n"
            else:
                report += f"- Real Money Buys (Code P): {clean_stats['buy_count']} txns | Total: ${clean_stats['total_buy_value_usd']:,.0f}\n"
                report += f"- Open Market Sells (Code S, adj. 10b5-1): {clean_stats['sell_count']} txns | Total: ${clean_stats['total_sell_value_usd']:,.0f}\n"
                report += f"- Net Fund Flow: ${net_flow:,.0f} ({clean_stats['insider_signal']})\n"

            report += self.t["it_advice"]
            return report
            
        except Exception as e:
            logger.error(f"InsiderTradingTool 异常: {e}")
            if "404" in str(e):
                return self.t["it_err_404"].format(clean_symbol=clean_symbol)
            return self.t["it_err_fail"].format(error=str(e))