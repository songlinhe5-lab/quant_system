import datetime
import logging
import asyncio
import aiohttp
import yfinance as yf
import pandas as pd
from typing import Dict, Any

from src.plugins.utils.cache_utils import async_ttl_cache
from src.core.agentic_tools import BaseTool

logger = logging.getLogger("MacroTools")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # MacroResonanceTool
        "mr_desc": "获取跨市场共振指标（美元、美债、黄金、比特币）的最新异动，用于辅助判断宏观流动性枯竭或系统性风险偏好切换。",
        "mr_err_fetch": "⚠️ 暂时无法从数据源拉取宏观指标。",
        "mr_err_no_sig": "未能识别到有效的宏观共振信号。",
        "mr_report_title": "【宏观流动性与跨市场共振诊断】\n",
        "mr_row": "- {name:6}: {price:<8} | 变动: {icon} {change_pct}% \n",
        "mr_adv_nuke": "\n🚨 [核弹级风险预警]: VIX恐慌指数涨超20%或原油单日暴涨超5%！市场面临严重的地缘政治或系统性崩盘风险。请立即输出 <VETO_EXECUTED> 阻断所有抄底与买入动作！",
        "mr_adv_risk_off": "\n🚨 [风险预警]: 美元与美债收益率同步大幅走强，全球流动性承压，风险资产（科技股/加密货币）可能面临估值回调。",
        "mr_adv_risk_on": "\n✅ [环境评估]: 宏观压力减缓，市场风险偏好处于良性区间。",
        "mr_err_exception": "宏观数据拉取失败: {error}",

        # EconomicCalendarTool
        "ec_desc": "查询未来 48 小时内即将公布的高影响力宏观经济数据（如美联储FOMC利率决议、CPI通胀数据、非农就业报告）。在执行买卖决策前调用此工具，以规避重大宏观数据发布瞬间的流动性枯竭与剧烈洗盘风险。",
        "ec_param_hours": "向前查看的小时数，默认为 48",
        "ec_report_title": "【宏观经济与流动性风险日历预警 (基准时间: {time_str} UTC)】\n🚨 警告级别：仅列出影响市场全局流动性的 HIGH-IMPACT 事件。\n\n",
        "ec_no_key": "⚠️ [Tool] Finnhub API Key 未配置，将使用模拟兜底逻辑。",
        # 🌟 核心修复：将“假装安全”替换为“诚实告知雷达盲区”
        "ec_fallback_unknown": "⚠️ [降级运行]: 宏观经济日历 API 未配置或连接失败，未来 48 小时内的宏观数据风险状态【未知】。\n\n💡 [诊断建议]: 请保持基础风控警惕，系统当前无法预判是否有突发宏观数据（如非农、CPI等）。建议依据盘口与价格行为 (Price Action) 谨慎决策，切勿假定宏观绝对安全。",
        "ec_row": "{idx}. [公布时间: {time} UTC] 🔴 {event} | 预期: {estimate} | 实际: {actual} \n",
        "ec_real_risk": "\n💡 [系统强制避险指令]: 即将面临重大宏观不确定性，市场极易触发流动性抽干。强烈建议【停止买入】(HOLD) 风险资产，或将置信度发射阈值硬性提升至 85% 以上！",
        "ec_real_safe": "✅ 未来 {hours} 小时内无 '核弹级' 宏观数据公布 (无 FOMC, CPI, NFP 等 US High-Impact 事件)。\n\n💡 [诊断建议]: 宏观日历处于'安全期'。可以放心基于个股技术面（RSI/MACD）和局部叙事执行买卖决策，因宏观数据暴雷导致踩踏的风险极低。",
        "ec_err_api": "Finnhub 宏观日历 API 请求失败，状态码: {status}"
    },
    "en": {
        # MacroResonanceTool
        "mr_desc": "Retrieve latest anomalies in cross-market resonance indicators (DXY, US10Y, Gold, BTC) to help determine macro liquidity drain or systemic risk appetite shifts.",
        "mr_err_fetch": "⚠️ Temporarily unable to fetch macro indicators from the data source.",
        "mr_err_no_sig": "Failed to identify any valid macro resonance signals.",
        "mr_report_title": "[Macro Liquidity & Cross-Market Resonance Diagnostics]\n",
        "mr_row": "- {name:6}: {price:<8} | Change: {icon} {change_pct}% \n",
        "mr_adv_nuke": "\n🚨 [NUCLEAR RISK ALERT]: Extreme daily surge in VIX (>20%) or Crude Oil (>5%) detected! Market faces geopolitical or systemic crash risks. You MUST output <VETO_EXECUTED> immediately to block all dip-buying and long positions!",
        "mr_adv_risk_off": "\n🚨 [RISK ALERT]: DXY and US10Y yield are surging simultaneously. Global liquidity is under pressure. Risk assets (Tech/Crypto) may face valuation pullbacks.",
        "mr_adv_risk_on": "\n✅ [Environment Assessment]: Macro pressure is easing. Market risk appetite is in a healthy range.",
        "mr_err_exception": "Failed to fetch macro data: {error}",

        # EconomicCalendarTool
        "ec_desc": "Query upcoming high-impact macroeconomic data (e.g., FOMC, CPI, NFP) within the next 48 hours. Call this tool before executing buy/sell decisions to avoid liquidity drain and severe whipsaws during major macro data releases.",
        "ec_param_hours": "Hours to look ahead, default is 48",
        "ec_report_title": "[Macroeconomic & Liquidity Risk Calendar Alert (Base Time: {time_str} UTC)]\n🚨 Alert Level: Listing ONLY HIGH-IMPACT events affecting global liquidity.\n\n",
        "ec_no_key": "⚠️ [Tool] Finnhub API Key not configured, falling back to simulated logic.",
        # 🌟 核心修复：英文版的兜底盲区提示
        "ec_fallback_unknown": "⚠️ [Degraded Mode]: Macro economic calendar API is not configured or offline. Macro data risk for the next 48 hours is [UNKNOWN].\n\n💡 [Diagnostic Advice]: Maintain standard risk control. The system cannot foresee sudden macro data releases (e.g., NFP, CPI). Make cautious decisions based on order book and price action. Do NOT assume absolute macro safety.",
        "ec_row": "{idx}. [Release Time: {time} UTC] 🔴 {event} | Est: {estimate} | Act: {actual} \n",
        "ec_real_risk": "\n💡 [System Mandatory Risk-Off Directive]: Imminent major macro uncertainty. Market is highly prone to liquidity drain. STRONGLY RECOMMEND [HOLD] on risk assets, or strictly raise confidence threshold to 85%+!",
        "ec_real_safe": "✅ No 'nuclear-level' macro data releases (No US High-Impact events like FOMC, CPI, NFP) in the next {hours} hours.\n\n💡 [Diagnostic Advice]: Macro calendar is in a 'Safe Window'. Buy/sell decisions can be safely executed based on technicals (RSI/MACD) and local narratives; risk of stampede due to macro data surprises is extremely low.",
        "ec_err_api": "Finnhub Macro Calendar API request failed, status code: {status}"
    }
}

# ==========================================
# 🌍 宏观共振探测器
# ==========================================
class MacroResonanceTool(BaseTool):
    """
    🌍 宏观共振探测器 (Macro Resonance Tool)
    作用：提取跨市场核心指标 (DXY, US10Y, Gold, BTC) 的异动，判断全场流动性与风险偏好。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: 
        return "get_macro_resonance"
    
    @property
    def description(self) -> str: 
        return self.t["mr_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}
    
    # 只需要加这一行，并发风暴瞬间化解！
    @async_ttl_cache(ttl_seconds=60)
    async def execute(self, **kwargs) -> Any:
        symbols = {
            "DXY": "UUP",       # 🌟 核心修复：使用 UUP (美元指数看涨ETF) 替代极易报错下架的期货 DX=F
            "US10Y": "^TNX",    # 十年期美债收益率
            "Gold": "GLD",      # 黄金 ETF
            "BTC": "BTC-USD",   # 比特币
            "VIX": "^VIX",      # 🌟 新增：恐慌指数
            "Oil": "CL=F"       # 🌟 新增：WTI原油期货 (地缘政治敏锐指标)
        }
        results = {}
        try:
            def fetch():
                data = yf.download(list(symbols.values()), period="5d", interval="1d", progress=False)
                
                # 精准处理 yfinance 的 MultiIndex 返回结构
                if data is not None and isinstance(data.columns, pd.MultiIndex):
                    if 'Close' in data.columns:
                        return data['Close']
                    elif 'Adj Close' in data.columns:
                        return data['Adj Close']
                return data
            
            df = await asyncio.to_thread(fetch)
            if df is None or df.empty:
                return self.t["mr_err_fetch"]

            for name, ticker in symbols.items():
                if ticker in df.columns:
                    series = df[ticker].dropna()
                    if len(series) >= 2:
                        curr = float(series.iloc[-1])
                        prev = float(series.iloc[-2])
                        pct_change = (curr - prev) / prev * 100
                        results[name] = {
                            "price": round(curr, 2), 
                            "change_pct": round(pct_change, 2)
                        }
            
            if not results:
                return self.t["mr_err_no_sig"]

            report = self.t["mr_report_title"]
            for k, v in results.items():
                icon = "📈" if v['change_pct'] > 0 else "📉"
                report += self.t["mr_row"].format(name=k, price=v['price'], icon=icon, change_pct=v['change_pct'])
            
            # 🌟 核心拦截逻辑：恐慌与战争指标判定
            vix_up = results.get("VIX", {}).get("change_pct", 0) > 20.0
            oil_up = results.get("Oil", {}).get("change_pct", 0) > 5.0
            dxy_up = results.get("DXY", {}).get("change_pct", 0) > 0.5
            us10y_up = results.get("US10Y", {}).get("change_pct", 0) > 2.0
            
            if vix_up or oil_up:
                # 触发核弹级预警，要求输出 VETO
                report += self.t["mr_adv_nuke"]
            if dxy_up and us10y_up:
                report += self.t["mr_adv_risk_off"]
            elif not dxy_up and not us10y_up:
                report += self.t["mr_adv_risk_on"]
                
            return report

        except Exception as e:
            logger.error(f"MacroResonanceTool 运行崩溃: {e}", exc_info=True)
            return self.t["mr_err_exception"].format(error=str(e))


# ==========================================
# 📅 宏观日历避险器
# ==========================================
class EconomicCalendarTool(BaseTool):
    """
    📅 宏观日历避险器 (Economic Calendar)
    作用：提取未来 24-48 小时内的极高影响力宏观经济事件（如 FOMC, CPI, NFP）。
    """
    def __init__(self, finnhub_api_key: str = "", language: str = "zh"):
        self.api_key = finnhub_api_key
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]
    
    @property
    def name(self) -> str:
        return "get_economic_calendar"
    
    @property
    def description(self) -> str:
        return self.t["ec_desc"]
    
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "lookahead_hours": {
                    "type": "integer",
                    "description": self.t["ec_param_hours"]
                }
            },
            "required": []
        }

    async def execute(self, lookahead_hours: int = 48, **kwargs) -> str:
        logger.info(f"🔍 [Tool] 发起网络请求提取宏观日历 (未来 {lookahead_hours} 小时)...")
        
        current_time = datetime.datetime.now(datetime.timezone.utc)
        time_str = current_time.strftime('%Y-%m-%d %H:%M')
        report = self.t["ec_report_title"].format(time_str=time_str)
        
        # 🌟 降级防线：如果 API 未配置，诚实告知大模型风险处于“未知”状态，而非假装安全
        if not self.api_key:
            logger.warning(self.t["ec_no_key"])
            report += self.t["ec_fallback_unknown"]
            return report

        # 🌟 真实物理网络调用逻辑 (Finnhub API)
        start_date = current_time.strftime('%Y-%m-%d')
        end_date = (current_time + datetime.timedelta(hours=lookahead_hours)).strftime('%Y-%m-%d')
        
        url = f"https://finnhub.io/api/v1/calendar/economic?from={start_date}&to={end_date}&token={self.api_key}"
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    calendar_events = data.get("economicCalendar", [])
                else:
                    raise Exception(self.t["ec_err_api"].format(status=response.status))
                    
        # 🌟 精准过滤：只关心美国 (US) 的高影响力 (high) 数据
        high_impact_events = []
        if calendar_events:
            for ev in calendar_events:
                if ev.get("country") == "US" and ev.get("impact") == "high":
                    high_impact_events.append(ev)
                    
        # 🌟 组装最终的大模型战报
        if high_impact_events:
            for idx, ev in enumerate(high_impact_events, 1):
                ev_time = ev.get("time", "Unknown" if self.language == "en" else "未知时间")
                ev_name = ev.get("event", "Unknown Event" if self.language == "en" else "未知事件")
                actual = ev.get("actual", "TBD" if self.language == "en" else "待公布")
                estimate = ev.get("estimate", "None" if self.language == "en" else "无预期")
                
                report += self.t["ec_row"].format(idx=idx, time=ev_time, event=ev_name, estimate=estimate, actual=actual)
                
            report += self.t["ec_real_risk"]
        else:
            report += self.t["ec_real_safe"].format(hours=lookahead_hours)
            
        return report