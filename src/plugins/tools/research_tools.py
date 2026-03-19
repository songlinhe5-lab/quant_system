import os
import glob
import logging
import pandas as pd
import fitz # PyMuPDF
import yfinance as yf
from typing import Dict, Any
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

class LocalResearchTool(BaseTool):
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
            return f"未找到 {symbol} 的本地研报目录 ({base_dir})。"
            
        reports_summary = []
        files = glob.glob(f"{base_dir}/*")
        
        for file_path in files[:3]: # 最多读取前 3 篇，防止上下文超载
            ext = file_path.split('.')[-1].lower()
            try:
                if ext in ['txt', 'md']:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        content = f.read()[:2000] # 截取前 2000 字
                        reports_summary.append(f"文件 [{os.path.basename(file_path)}]:\n{content}...")
                elif ext == 'pdf':
                    doc = fitz.open(file_path)
                    text = ""
                    for i in range(min(3, doc.page_count)):
                        page = doc.load_page(i)
                        page_text = page.get_text()
                        if isinstance(page_text, str):
                            text += page_text
                        else:
                            text += str(page_text)
                    reports_summary.append(f"PDF [{os.path.basename(file_path)}]:\n{text[:2000]}...")
            except Exception as e:
                logger.error(f"解析文件 {file_path} 失败: {e}")
                
        if not reports_summary:
            return f"目录存在，但未能成功解析任何研报内容。"
        return "\n\n---\n\n".join(reports_summary)

class EarningsConsensusTool(BaseTool):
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
        symbol = format_yf_symbol(symbol)
        try:
            tk = yf.Ticker(symbol)
            earnings_dates = tk.earnings_dates
            if earnings_dates is None or earnings_dates.empty:
                return {"error": "未找到财报日历数据"}
                
            # 获取最近一次已发布的财报
            past_earnings = earnings_dates[earnings_dates.index < pd.Timestamp.now(tz='UTC')].head(1)
            if past_earnings.empty:
                return {"error": "无近期财报数据"}
                
            est_eps = past_earnings['EPS Estimate'].iloc[0]
            act_eps = past_earnings['Reported EPS'].iloc[0]
            surprise = past_earnings['Surprise(%)'].iloc[0]
            
            return {
                "report_date": str(past_earnings.index[0].date()),
                "eps_estimate": est_eps,
                "eps_actual": act_eps,
                "surprise_pct": round(surprise * 100, 2) if pd.notna(surprise) else "N/A",
                "conclusion": "BEAT (超预期)" if act_eps > est_eps else "MISS (不及预期)"
            }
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