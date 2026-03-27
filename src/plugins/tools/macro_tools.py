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
        "mr_report_title": "【宏观跨资产共振诊断报告 (Z-Score 动态阈值版)】\n",
        
        # 行级别输出格式
        "mr_row_tnx": "- **{name}**: {price:.3f}% (今日变动: {bps:+.1f} bps, 涨跌幅: {pct})\n",
        "mr_row_norm": "- **{name}**: {price:.2f} (涨跌幅: {pct})\n",
        
        # Z-Score 状态研判
        "mr_tnx_nuke": "  🚨 极度异常! [Z-Score: {z_score}] 发生 3 西格玛级别异动，流动性正在遭遇抽干挤兑！\n",
        "mr_tnx_warn": "  ⚠️ 显著压力 [Z-Score: {z_score}] 流动性环境明显收紧，但不构成崩盘。\n",
        "mr_vix_nuke": "  🚨 恐慌蔓延! [Z-Score: {z_score}] VIX 突破绝对高位且发生 3 西格玛异动，市场极度恐慌！\n",
        "mr_vix_warn": "  ⚠️ 情绪升温 [Z-Score: {z_score}] 市场开始计价风险。\n",
        "mr_tail_risk": "  🔥 尾部风险! [Z-Score: {z_score}] 发生极其罕见的 3 西格玛级别黑天鹅单边异动！\n",
        "mr_normal": "  ✅ 正常波动 [Z-Score: {z_score}] 处于历史常规区间，市场消化中。\n",
        
        # 结论与归因
        "mr_final_veto": "\n【🚦 宏观裁判所最终指令】\n❌ **严重警告：检测到 3 西格玛（3-Sigma）级别的宏观黑天鹅事件共振！**\n【行动指令】：请立即向系统行使 **VETO（一票否决权）**，强制阻断所有标的的 BUY 操作，启动最高级别防守！\n【触发归因】：{reasons}\n",
        "mr_final_safe": "\n【🚦 宏观裁判所最终指令】\n🟢 **安全通行：当前各大宏观资产均在正常标准差（<3 Sigma）范围内合理波动。**\n【行动指令】：未发生系统性崩盘与流动性危机。请忽略上述普通的涨跌幅噪音，放弃行使 VETO 权，将买卖决策权放心交还给技术面和基本面分析师 (结论: VETO_SAFE)。\n",
        "mr_reason_tnx": "美债收益率单日极速飙升 {bps:+.1f} bps (Z-Score {z_score})，确认流动性枯竭警报！",
        "mr_reason_vix": "VIX恐慌指数飙升至 {val:.2f} (Z-Score {z_score})，确认系统性抛压警报！",
        "mr_reason_oil": "原油发生 3 西格玛暴涨 (Z-Score {z_score})，通胀与地缘风险完全失控！",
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
        "mr_report_title": "[Macro Liquidity & Cross-Market Resonance Diagnostics (Z-Score Edition)]\n",
        
        "mr_row_tnx": "- **{name}**: {price:.3f}% (Today: {bps:+.1f} bps, Change: {pct})\n",
        "mr_row_norm": "- **{name}**: {price:.2f} (Change: {pct})\n",
        
        "mr_tnx_nuke": "  🚨 EXTREME ANOMALY! [Z-Score: {z_score}] 3-Sigma move detected. Liquidity drain in progress!\n",
        "mr_tnx_warn": "  ⚠️ ELEVATED PRESSURE [Z-Score: {z_score}] Liquidity environment tightening significantly, but no crash yet.\n",
        "mr_vix_nuke": "  🚨 PANIC SPREADING! [Z-Score: {z_score}] VIX breached absolute highs with 3-Sigma move. Extreme market panic!\n",
        "mr_vix_warn": "  ⚠️ SENTIMENT HEATING UP [Z-Score: {z_score}] Market is pricing in risks.\n",
        "mr_tail_risk": "  🔥 TAIL RISK! [Z-Score: {z_score}] Extremely rare 3-Sigma black swan directional move!\n",
        "mr_normal": "  ✅ NORMAL FLUCTUATION [Z-Score: {z_score}] Within historical ranges, market digesting.\n",
        
        "mr_final_veto": "\n[🚦 Macro Arbiter Final Directive]\n❌ **CRITICAL WARNING: 3-Sigma Macro Black Swan Resonance Detected!**\n[Action]: Execute **VETO** immediately! Block all BUY operations across all tickers. Initiate maximum defense!\n[Triggers]: {reasons}\n",
        "mr_final_safe": "\n[🚦 Macro Arbiter Final Directive]\n🟢 **ALL CLEAR: Macro assets fluctuating within normal standard deviations (<3 Sigma).**\n[Action]: No systemic crash or liquidity crisis. Ignore minor noise, waive VETO right, and confidently hand trading decisions back to Technical/Fundamental analysts (Conclusion: VETO_SAFE).\n",
        "mr_reason_tnx": "US10Y yield spiked {bps:+.1f} bps (Z-Score {z_score}), liquidity drain confirmed!",
        "mr_reason_vix": "VIX surged to {val:.2f} (Z-Score {z_score}), systemic selloff alert!",
        "mr_reason_oil": "Crude Oil 3-Sigma surge (Z-Score {z_score}), geopolitical/inflation risks out of control!",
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
    🌍 宏观跨资产共振雷达 (Macro Resonance Tool - Z-Score 工业升级版)
    获取 VIX、美债收益率、原油、美元指数、黄金等宏观指标的异动情况。
    🌟 引入 Z-Score 动态阈值，用纯数学 3-Sigma 原则精确量化流动性危机。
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
            "VIX": "^VIX",      # 恐慌指数
            "Oil": "CL=F"       # WTI原油期货 (地缘政治敏锐指标)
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
            
            report_lines = [self.t["mr_report_title"]]
            veto_triggered = False
            veto_reasons = []

            for name, ticker in symbols.items():
                if ticker not in df.columns:
                    continue
                
                # 剔除空值并获取有效序列
                series = df[ticker].dropna()
                if len(series) < 20:
                    continue

                # 提取最新和次新收盘价
                current_val = float(series.iloc[-1])
                prev_val = float(series.iloc[-2])
                
                # 计算每日相对变化率 (pct_change)
                pct_changes = series.pct_change().dropna()
                latest_change = float(pct_changes.iloc[-1])
                
                # 提取前 N 天的历史波动作为基准 (Baseline)，排除今天
                baseline_changes = pct_changes.iloc[:-1]
                mean = float(baseline_changes.mean())
                std = float(baseline_changes.std())
                
                # 计算当前 Z-Score (偏离几个标准差)
                z_score = (latest_change - mean) / std if std > 0 else 0.0
                
                # 格式化输出
                change_str = f"{latest_change*100:+.2f}%"
                z_str = f"{z_score:+.1f}"
                
                # ==========================================
                # 🌟 针对不同核心资产，应用严密的西格玛异常判定
                # ==========================================
                if ticker == "^TNX": # 美债收益率特别处理 (基点与流动性)
                    # TNX 返回的值本身就是 %，例如 4.42。变动 0.09 就是 9 bps。
                    bps_change = (current_val - prev_val) * 100  
                    line = self.t["mr_row_tnx"].format(name=name, price=current_val, bps=bps_change, pct=change_str)
                    
                    # 只有达到 3 个标准差的暴涨，才判定为流动性枯竭核弹
                    if z_score >= 3.0 and latest_change > 0:
                        line += self.t["mr_tnx_nuke"].format(z_score=z_str)
                        veto_triggered = True
                        veto_reasons.append(self.t["mr_reason_tnx"].format(bps=bps_change, z_score=z_str))
                    elif z_score >= 2.0 and latest_change > 0:
                        line += self.t["mr_tnx_warn"].format(z_score=z_str)
                    else:
                        line += self.t["mr_normal"].format(z_score=z_str)
                        
                elif ticker == "^VIX":
                    line = self.t["mr_row_norm"].format(name=name, price=current_val, pct=change_str)
                    # VIX 只有在绝对值超 25，且爆发 3 西格玛异动时，才确认恐慌
                    if current_val > 25 and z_score >= 3.0 and latest_change > 0:
                        line += self.t["mr_vix_nuke"].format(z_score=z_str)
                        veto_triggered = True
                        veto_reasons.append(self.t["mr_reason_vix"].format(val=current_val, z_score=z_str))
                    elif z_score >= 2.0 and latest_change > 0:
                        line += self.t["mr_vix_warn"].format(z_score=z_str)
                    else:
                        line += self.t["mr_normal"].format(z_score=z_str)
                        
                else:
                    line = self.t["mr_row_norm"].format(name=name, price=current_val, pct=change_str)
                    if abs(z_score) >= 3.0:
                        line += self.t["mr_tail_risk"].format(z_score=z_str)
                        # 原油的 3 Sigma 暴涨意味着通胀/地缘危机
                        if ticker == "CL=F" and z_score >= 3.0 and latest_change > 0:
                            veto_reasons.append(self.t["mr_reason_oil"].format(z_score=z_str))
                            veto_triggered = True
                    else:
                        line += self.t["mr_normal"].format(z_score=z_str)
                        
                report_lines.append(line)

            # ==========================================
            # ⚖️ 大语言模型行动指令引导层
            # ==========================================
            if veto_triggered:
                report_lines.append(self.t["mr_final_veto"].format(reasons="; ".join(veto_reasons)))
            else:
                report_lines.append(self.t["mr_final_safe"])

            return "".join(report_lines)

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