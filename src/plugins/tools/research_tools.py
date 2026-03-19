import os
import glob
import logging
import asyncio
import pandas as pd
from typing import Dict, Any
import yfinance as yf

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
# 📚 本地深度研报读取器
# ==========================================
class LocalResearchTool(BaseTool):
    """读取并解析本地 PDF/TXT 投研报告"""
    @property
    def name(self) -> str: return "read_local_research"
    
    @property
    def description(self) -> str: 
        return "读取并解析本地系统中关于特定股票的投行深度研报 (支持 PDF, TXT, MD 格式)。用于获取基本面长线定调。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {"symbol": {"type": "string", "description": "股票代码, 如 AAPL"}},
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        symbol = format_yf_symbol(kwargs.get("symbol", ""))
        base_dir = f"data/research_reports/{symbol}"
        if not os.path.exists(base_dir):
            return f"⚪ 未找到 {symbol} 的本地研报目录 ({base_dir})。请跳过本地研报检索。"
            
        reports_summary = []
        files = glob.glob(f"{base_dir}/*")
        
        for file_path in files[:3]: # 最多读取前 3 篇，防止上下文超载
            ext = file_path.split('.')[-1].lower()
            try:
                if ext in ['txt', 'md']:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        content = f.read()[:2000] # 截取前 2000 字
                        reports_summary.append(f"📄 文本研报 [{os.path.basename(file_path)}]:\n{content}...")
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
                    reports_summary.append(f"📑 PDF研报 [{os.path.basename(file_path)}]:\n{text[:2000]}...")
            except Exception as e:
                logger.error(f"解析文件 {file_path} 失败: {e}")
                
        if not reports_summary:
            return f"⚪ 目录存在，但未能成功解析任何研报内容。"
        return f"【{symbol} 本地研报摘要】\n\n" + "\n\n---\n\n".join(reports_summary)

# ==========================================
# 📊 财报预期差分析器
# ==========================================
class EarningsConsensusTool(BaseTool):
    """提取公司财报的预期差 (Surprise)"""
    @property
    def name(self) -> str: return "get_earnings_consensus"
    
    @property
    def description(self) -> str: 
        return "获取华尔街对公司最近一次财报的 EPS 和营收预期差 (Beat/Miss)，判断业绩是否超预期。"
        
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
                return f"⚪ 暂无 {symbol} 的近期财报预期差数据。"
                
            est_eps = past_earnings['EPS Estimate'].iloc[0]
            act_eps = past_earnings['Reported EPS'].iloc[0]
            surprise = past_earnings['Surprise(%)'].iloc[0]
            
            report_date = str(past_earnings.index[0].date())
            conclusion = "🟢 BEAT (业绩超预期)" if act_eps > est_eps else "🔴 MISS (业绩不及预期)"
            surprise_str = f"{round(surprise * 100, 2)}%" if pd.notna(surprise) else "N/A"
            
            # 🌟 优化：将字典转为对大模型友好的自然语言战报
            report = f"【{symbol} 最近一期财报业绩 (公布日: {report_date})】\n"
            report += f"- 华尔街预期 EPS: {est_eps}\n"
            report += f"- 实际交付 EPS: {act_eps}\n"
            report += f"- 预期差 (Surprise): {surprise_str}\n"
            report += f"- 机构定调: {conclusion}\n"
            return report
            
        except Exception as e:
            logger.error(f"EarningsConsensusTool 异常: {e}")
            return f"获取财报预期失败: {e}"

# ==========================================
# 🕵️ 高管内幕交易追踪器
# ==========================================
class InsiderTradingTool(BaseTool):
    """追踪内部高管真金白银的买卖"""
    @property
    def name(self) -> str: return "get_insider_trades"
    
    @property
    def description(self) -> str: 
        return "追踪公司高管、董事近期的内部公开市场交易记录 (SEC Form 4)。判断内部人是在套现还是抄底。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}

    async def execute(self, **kwargs) -> Any:
        symbol = kwargs.get("symbol", "").upper()
        if not symbol: 
            return "⚠️ 缺少股票代码"

        clean_symbol = symbol.replace("US.", "")

        # 🌟 核心升级：工具链式路由引导 (Tool Chaining Routing)
        if "HK." in symbol or ".HK" in symbol or any(char.isdigit() for char in symbol):
            logger.info(f"🛡️ [内务拦截] 自动阻断港股 {symbol} 内幕查询，并向 AI 下发搜索路由指令。")
            search_kw = f"{clean_symbol} 高管 增持 减持 内部交易 最新消息"
            
            return (
                f"⚪ [系统拦截与动态路由] 暂无法通过原生 API 获取非美股 ({symbol}) 的结构化内幕交易数据。\n"
                f"💡 [智能体最高指令]: 请你立即调用 `search_web_narrative` 工具，"
                f"并严格使用查询词: \"{search_kw}\" ，来间接查探近期是否有关于该股票高管抛售或大举抄底的新闻报道。\n"
                f"如果搜索后依然没有相关情报，再跳过此维度。"
            )
            
        try:
            def fetch():
                tk = yf.Ticker(clean_symbol)
                insider = tk.insider_transactions
                if insider is None or insider.empty:
                    return None
                return insider.head(5) # 取最近 5 笔交易
                
            data = await asyncio.to_thread(fetch)
            if data is None:
                return f"⚪ 近期无 {clean_symbol} 的高管公开交易记录。"
                
            net_shares = data['Shares'].sum() if 'Shares' in data else 0
            net_activity = "🟢 总体处于 Accumulation (净买入/抄底)" if net_shares > 0 else "🔴 总体处于 Distribution (净抛售/套现)"
            
            # 🌟 优化：将 DataFrame/Dict 转为清晰的 Markdown 列表
            report = f"【{clean_symbol} 近期高管内幕交易追踪】\n"
            report += f"整体趋势定调: {net_activity}\n\n交易明细：\n"
            
            for idx, row in data.iterrows():
                date_str = str(idx)[:10] if not isinstance(idx, int) else "最近"
                if 'Start Date' in row: date_str = str(row['Start Date'])[:10]
                
                shares = row.get('Shares', 0)
                value = row.get('Value', 0)
                insider_name = row.get('Insider', 'Unknown')
                
                action = "买入" if value > 0 else "卖出" if value < 0 else "行权"
                report += f"- {date_str} | {action} | 高管: {insider_name} | 数量: {shares} 股 | 价值: ${abs(value):,.0f}\n"

            report += "\n💡 [战术建议]: 重点关注真金白银买入。如果内部人在暴跌后大举买入，通常是强烈的见底护盘信号。"
            return report
            
        except Exception as e:
            logger.error(f"InsiderTradingTool 异常: {e}")
            if "404" in str(e):
                return f"⚪ [数据缺失] 数据源中未找到 {clean_symbol} 的内幕交易数据。"
            return f"获取内幕交易失败: {e}"