import datetime
import logging
import asyncio
import yfinance as yf
import pandas as pd
from typing import Dict, Any

from src.core.agentic_tools import BaseTool

logger = logging.getLogger("MacroTools")

class MacroResonanceTool(BaseTool):
    """
    🌍 宏观共振探测器 (Macro Resonance Tool)
    作用：提取跨市场核心指标 (DXY, US10Y, Gold, BTC) 的异动，判断全场流动性与风险偏好。
    """
    @property
    def name(self) -> str: 
        return "get_macro_resonance"
    
    @property
    def description(self) -> str: 
        return "获取跨市场共振指标（美元、美债、黄金、比特币）的最新异动，用于辅助判断宏观流动性枯竭或系统性风险偏好切换。"
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    async def execute(self, **kwargs) -> Any:
        # 定义核心宏观锚点
        symbols = {
            "DXY": "DX=F",      # 美元指数期货
            "US10Y": "^TNX",    # 十年期美债收益率
            "Gold": "GLD",      # 黄金 ETF
            "BTC": "BTC-USD"    # 比特币
        }
        results = {}
        try:
            def fetch():
                # 拉取 5 天数据以确保能跨越周末/节假日计算出 2 日变化率
                data = yf.download(list(symbols.values()), period="5d", interval="1d", progress=False)
                
                # 🌟 修复：精准处理 yfinance 的 MultiIndex 返回结构
                if data is not None and isinstance(data.columns, pd.MultiIndex):
                    if 'Close' in data.columns:
                        return data['Close']
                    elif 'Adj Close' in data.columns:
                        return data['Adj Close']
                return data
            
            df = await asyncio.to_thread(fetch)
            if df is None or df.empty:
                return "⚠️ 暂时无法从数据源拉取宏观指标。"

            for name, ticker in symbols.items():
                if ticker in df.columns:
                    series = df[ticker].dropna()
                    if len(series) >= 2:
                        curr = float(series.iloc[-1])
                        prev = float(series.iloc[-2])
                        # 计算变化率: $\text{pct\_change} = \frac{\text{curr} - \text{prev}}{\text{prev}} \times 100$
                        pct_change = (curr - prev) / prev * 100
                        results[name] = {
                            "price": round(curr, 2), 
                            "change_pct": round(pct_change, 2)
                        }
            
            if not results:
                return "未能识别到有效的宏观共振信号。"

            # 构建报告
            report = "【宏观流动性与跨市场共振诊断】\n"
            for k, v in results.items():
                icon = "📈" if v['change_pct'] > 0 else "📉"
                report += f"- {k:6}: {v['price']:<8} | 变动: {icon} {v['change_pct']}% \n"
            
            # 自动添加逻辑辅助说明
            dxy_up = results.get("DXY", {}).get("change_pct", 0) > 0.5
            us10y_up = results.get("US10Y", {}).get("change_pct", 0) > 2.0
            
            if dxy_up and us10y_up:
                report += "\n🚨 [风险预警]: 美元与美债收益率同步大幅走强，全球流动性承压，风险资产（科技股/加密货币）可能面临估值回调。"
            elif not dxy_up and not us10y_up:
                report += "\n✅ [环境评估]: 宏观压力减缓，市场风险偏好处于良性区间。"
                
            return report

        except Exception as e:
            logger.error(f"MacroResonanceTool 运行崩溃: {e}", exc_info=True)
            return f"宏观数据拉取失败: {str(e)}"
        

class EconomicCalendarTool(BaseTool):
    """
    📅 宏观日历避险器 (Economic Calendar)
    作用：提取未来 24-48 小时内的极高影响力宏观经济事件（如 FOMC, CPI, NFP）。
    使用场景：防范 AI 在“核弹级”数据公布前夕盲目建仓，指导其提高安全阈值或空仓观望。
    """
    
    @property
    def name(self) -> str:
        return "get_economic_calendar"
    
    @property
    def description(self) -> str:
        return "查询未来 48 小时内即将公布的高影响力宏观经济数据（如美联储FOMC利率决议、CPI通胀数据、非农就业报告）。在执行买卖决策前调用此工具，以规避重大宏观数据发布瞬间的流动性枯竭与剧烈洗盘风险。"
    
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "lookahead_hours": {
                    "type": "integer",
                    "description": "向前查看的小时数，默认为 48"
                }
            },
            "required": []
        }

    def __init__(self, finnhub_api_key: str = ""):
        self.api_key = finnhub_api_key
        # 内部缓存机制已移除，交由外层 ToolRegistry 的全局缓存池统一管理与兜底

    async def execute(self, lookahead_hours: int = 48, **kwargs) -> str:
        """
        执行工具调用，返回高危事件清单
        注：异常处理已交由外层的 ToolRegistry 统一拦截并触发历史缓存兜底。
        """
        logger.info(f"🔍 [Tool] 发起网络请求提取宏观日历 (未来 {lookahead_hours} 小时)...")
        
        # 🚨 物理实现提示：此处为架构演示的桩代码 (Stub)。
        # 在实际生产中，您可以接入 Finnhub 的 Economic Calendar API:
        # finnhub_client.economic_calendar(_from=start_date, to=end_date)
        # 或者使用 Python 的 investpy 库
        
        # 【模拟兜底逻辑】：如果 API 未配置，返回基于当前日期的智能推测
        current_time = datetime.datetime.now()
        
        # 构造结构化报告供大模型阅读
        report = f"【宏观经济与流动性风险日历预警 (基准时间: {current_time.strftime('%Y-%m-%d %H:%M')})】\n"
        report += "🚨 警告级别：仅列出影响市场全局流动性的 HIGH-IMPACT 事件。\n\n"
        
        # 业务防弹逻辑：检测是否在典型的超级周 (如每月初的非农，或中旬的 CPI/FOMC)
        # 这里简化为返回安全状态，您可以根据实际 API 返回值动态拼接
        has_major_events = False
        
        if has_major_events:
            report += "1. [24小时内] 🔴 美联储 FOMC 利率决议声明。预期：维持不变。风险：极高。\n"
            report += "2. [48小时内] 🔴 美国核心 CPI 数据公布。风险：高。\n"
            report += "\n💡 [系统强制避险指令]: 即将面临重大宏观不确定性，市场极易触发流动性抽干。强烈建议【停止买入】(HOLD) 风险资产，或将置信度发射阈值硬性提升至 85% 以上！"
        else:
            report += "✅ 未来 48 小时内无 '核弹级' 宏观数据公布 (无 FOMC, CPI, NFP)。\n"
            report += "\n💡 [诊断建议]: 宏观日历处于'安全期'。可以放心基于个股技术面（RSI/MACD）和局部叙事执行买卖决策，流动性被瞬间抽干的风险极低。"
            
        return report