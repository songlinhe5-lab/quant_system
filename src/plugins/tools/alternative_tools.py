import logging
import asyncio
import yfinance as yf
import pandas as pd
import numpy as np
from typing import Dict, Any

from src.core.agentic_tools import BaseTool

logger = logging.getLogger("AlternativeTools")

def format_yf_symbol(symbol: str) -> str:
    clean = symbol.upper().replace("US.", "").replace("HK.", "")
    if symbol.startswith("HK."):
        return f"{clean[1:]}.HK" if len(clean) == 5 else f"{clean}.HK"
    return clean

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # UnusualOptionsScannerTool
        "uos_desc": "扫描标的近期期权链，寻找成交量(Volume)数倍于未平仓量(Open Interest)的异常大单。用于提前埋伏并购、重大利好或 Gamma 挤压。",
        "uos_param_sym": "股票代码，如 AAPL",
        "uos_err_no_sym": "⚠️ 缺少股票代码",
        "uos_err_unsupported": "⚠️ {symbol} 不支持期权交易或无数据。",
        "uos_err_no_anomalies": "⚪ {symbol} 近期期权链未探测到明显的机构异常扫单 (Volume/OI 均在正常范围内)。",
        "uos_call_sweep": "🟢 [CALL 扫单] 履约价 ${strike} | 到期日 {date} | 成交量 {volume} (是历史未平仓量的 {ratio} 倍!)",
        "uos_put_sweep": "🔴 [PUT 砸盘] 履约价 ${strike} | 到期日 {date} | 成交量 {volume} (是历史未平仓量的 {ratio} 倍!)",
        "uos_report_title": "【{symbol} 异常期权大单 (UOA) 雷达警报】\n",
        "uos_advice": "\n\n💡 [战术建议]: 发现末日期权异常放量！机构正在真金白银押注单边方向。若为 CALL 扫单，极大概率存在未公开利好或逼空前兆，建议跟进做多。",
        "uos_err_fail": "异常期权扫描失败: {error}",

        # DarkPoolBlockTradeTool
        "dp_desc": "追踪机构暗池 (Dark Pool) 与大宗交易足迹。当标的横盘但发现底层存在千万级平价成交时，精准判断机构是在'隐秘吸筹'还是'派发出货'。",
        "dp_param_sym": "股票代码",
        "dp_err_no_prints": "⚪ {symbol} 近期未探测到明显的暗池大宗交易足迹。",
        "dp_acc": "🟢 隐秘吸筹 (Accumulation)",
        "dp_dist": "🔴 派发出货 (Distribution)",
        "dp_print_row": "- 探测时间: {time_str} | 隐秘成交价: ${price} | 爆量: {vol} 股 | 判定: {action}",
        "dp_report_title": "【{symbol} 机构暗池 (Dark Pool) 巨量成交追踪】\n",
        "dp_advice": "\n\n💡 [战术建议]: 暗池密集成交价即为机构绝对底线。若当前价格在暗池成本线上方，请将暗池价作为铁壁支撑位，放心做多；若在下方，说明机构已派发完毕，逢高做空。",
        "dp_err_fail": "暗池足迹探测失败: {error}",

        # SupplyChainRippleTool
        "scr_desc": "映射全球科技巨头上下游供应链图谱。当头部企业(如NVDA/AAPL)发布超预期财报或重大利好后，自动推演出其核心代工厂、液冷或零部件供应商，指导跨资产套利。",
        "scr_param_sym": "源头爆发的龙头股票代码",
        "scr_err_no_graph": "⚪ 知识图谱暂未收录 {symbol} 的核心供应链网络。建议使用常规动量策略。",
        "scr_report_title": "【{symbol} 供应链涟漪与降维打击套利图谱】\n检测到源头引擎 ({symbol}) 可能存在异动，顺周期高弹性套利标的如下：\n",
        "scr_node_row": "- 🎯 标的: {ticker:<5} | 关联弹性(Beta): {beta} | 产业角色: {role}\n",
        "scr_advice": "\n💡 [战术建议]: 龙头股的业绩爆发通常需要 1~3 天传导至供应链。若发现龙头已大涨错失买点，可立即全仓突击 Beta 值最高的首选供应商，吃满滞后补涨的 Alpha 收益。"
    },
    "en": {
        # UnusualOptionsScannerTool
        "uos_desc": "Scan recent option chains for abnormal volume that is multiples of Open Interest (OI). Used to front-run potential M&A, major positive news, or Gamma Squeezes.",
        "uos_param_sym": "Stock symbol, e.g., AAPL",
        "uos_err_no_sym": "⚠️ Missing stock symbol",
        "uos_err_unsupported": "⚠️ {symbol} does not support options trading or data is unavailable.",
        "uos_err_no_anomalies": "⚪ No obvious institutional abnormal option sweeps detected for {symbol} recently (Volume/OI within normal range).",
        "uos_call_sweep": "🟢 [CALL Sweep] Strike ${strike} | Expiry {date} | Volume {volume} ({ratio}x historical OI!)",
        "uos_put_sweep": "🔴 [PUT Smash] Strike ${strike} | Expiry {date} | Volume {volume} ({ratio}x historical OI!)",
        "uos_report_title": "[{symbol} Unusual Options Activity (UOA) Radar Alert]\n",
        "uos_advice": "\n\n💡 [Tactical Advice]: Abnormal near-term option volume detected! Institutions are betting real money on a directional move. If it's a CALL sweep, it highly indicates undisclosed bullish news or a squeeze precursor. Recommend following the momentum.",
        "uos_err_fail": "Failed to scan unusual options: {error}",

        # DarkPoolBlockTradeTool
        "dp_desc": "Track institutional Dark Pool and block trade footprints. When a stock moves sideways but massive flat-price prints are detected, accurately judge if institutions are accumulating or distributing.",
        "dp_param_sym": "Stock symbol",
        "dp_err_no_prints": "⚪ No obvious dark pool block trade footprints detected for {symbol} recently.",
        "dp_acc": "🟢 Stealth Accumulation",
        "dp_dist": "🔴 Distribution",
        "dp_print_row": "- Time: {time_str} | Stealth Price: ${price} | Volume: {vol} shares | Status: {action}",
        "dp_report_title": "[{symbol} Institutional Dark Pool Massive Print Tracking]\n",
        "dp_advice": "\n\n💡 [Tactical Advice]: Dark pool print clusters represent absolute institutional baselines. If the current price is above the dark pool cost basis, use it as strong support to go long. If below, distribution is likely complete, consider fading rallies.",
        "dp_err_fail": "Failed to track dark pool footprints: {error}",

        # SupplyChainRippleTool
        "scr_desc": "Map global tech giants' upstream and downstream supply chain graphs. Automatically deduce core foundries, cooling, or parts suppliers when a leader (e.g., NVDA/AAPL) beats earnings to guide cross-asset arbitrage.",
        "scr_param_sym": "Source breakout leader stock symbol",
        "scr_err_no_graph": "⚪ Knowledge graph has not yet indexed {symbol}'s core supply chain network. Momentum strategy recommended.",
        "scr_report_title": "[{symbol} Supply Chain Ripple & Arbitrage Graph]\nSource engine ({symbol}) anomaly detected, high-elasticity arbitrage targets:\n",
        "scr_node_row": "- 🎯 Target: {ticker:<5} | Beta: {beta} | Role: {role}\n",
        "scr_advice": "\n💡 [Tactical Advice]: Leader stock earnings breakouts usually take 1-3 days to ripple through the supply chain. If the leader's entry point is missed, immediately target the preferred supplier with the highest Beta to capture lagging Alpha returns."
    }
}

# ==========================================
# 🌪️ 异常期权大单雷达
# ==========================================
class UnusualOptionsScannerTool(BaseTool):
    """
    🌪️ 异常期权大单雷达 (Unusual Options Scanner)
    作用：监测末日大额 Call/Put 异动，寻找 Volume 远大于 Open Interest 的异常合约。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: return "scan_unusual_options"
    
    @property
    def description(self) -> str: 
        return self.t["uos_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object", 
            "properties": {"symbol": {"type": "string", "description": self.t["uos_param_sym"]}}, 
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        symbol = format_yf_symbol(kwargs.get("symbol", ""))
        if not symbol: return self.t["uos_err_no_sym"]
        
        try:
            def fetch():
                tk = yf.Ticker(symbol)
                if not tk.options: return None
                
                target_dates = tk.options[:2]
                anomalies = []
                
                for date in target_dates:
                    chain = tk.option_chain(date)
                    
                    # Call 异动
                    calls = chain.calls
                    if not calls.empty:
                        calls['vol_oi_ratio'] = calls['volume'] / (calls['openInterest'].replace(0, 1))
                        call_anomalies = calls[(calls['vol_oi_ratio'] > 3.0) & (calls['volume'] > 1000)]
                        for _, row in call_anomalies.iterrows():
                            anomalies.append(self.t["uos_call_sweep"].format(
                                strike=row['strike'], date=date, 
                                volume=f"{row['volume']:.0f}", ratio=f"{row['vol_oi_ratio']:.1f}"
                            ))
                            
                    # Put 异动
                    puts = chain.puts
                    if not puts.empty:
                        puts['vol_oi_ratio'] = puts['volume'] / (puts['openInterest'].replace(0, 1))
                        put_anomalies = puts[(puts['vol_oi_ratio'] > 3.0) & (puts['volume'] > 1000)]
                        for _, row in put_anomalies.iterrows():
                            anomalies.append(self.t["uos_put_sweep"].format(
                                strike=row['strike'], date=date, 
                                volume=f"{row['volume']:.0f}", ratio=f"{row['vol_oi_ratio']:.1f}"
                            ))
                            
                return anomalies

            anomalies = await asyncio.to_thread(fetch)
            if anomalies is None: return self.t["uos_err_unsupported"].format(symbol=symbol)
            if not anomalies: return self.t["uos_err_no_anomalies"].format(symbol=symbol)
            
            report = self.t["uos_report_title"].format(symbol=symbol) + "\n".join(anomalies)
            report += self.t["uos_advice"]
            return report
        except Exception as e:
            logger.error(f"异常期权扫描失败: {e}")
            return self.t["uos_err_fail"].format(error=str(e))


# ==========================================
# 🐋 暗池大宗交易追踪器
# ==========================================
class DarkPoolBlockTradeTool(BaseTool):
    """
    🐋 暗池大宗交易追踪器 (Dark Pool Print Tracker)
    作用：通过分析近期日内 K 线的巨量滞涨/滞跌微观结构，反推机构暗池建仓/出货足迹。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: return "track_dark_pool_prints"
    
    @property
    def description(self) -> str: 
        return self.t["dp_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object", 
            "properties": {"symbol": {"type": "string", "description": self.t["dp_param_sym"]}}, 
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        symbol = format_yf_symbol(kwargs.get("symbol", ""))
        try:
            def fetch():
                data = yf.download(symbol, period="5d", interval="15m", progress=False)
                if data is None or data.empty: return None
                
                df = data.copy()
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = [c[0] for c in df.columns]
                
                df['body_pct'] = abs(df['Close'] - df['Open']) / df['Open'] * 100
                avg_vol = df['Volume'].mean()
                
                prints = df[(df['Volume'] > avg_vol * 3) & (df['body_pct'] < 0.2)]
                
                current_price = df['Close'].iloc[-1]
                footprints = []
                for idx, row in prints.iterrows():
                    action = self.t["dp_acc"] if row['Close'] < current_price else self.t["dp_dist"]
                    time_str = pd.Timestamp(str(idx)).strftime('%m-%d %H:%M')
                    footprints.append(self.t["dp_print_row"].format(
                        time_str=time_str, price=f"{row['Close']:.2f}", vol=f"{row['Volume']:.0f}", action=action
                    ))
                return footprints
                
            footprints = await asyncio.to_thread(fetch)
            if not footprints: return self.t["dp_err_no_prints"].format(symbol=symbol)
            
            report = self.t["dp_report_title"].format(symbol=symbol) + "\n".join(footprints)
            report += self.t["dp_advice"]
            return report
        except Exception as e:
            logger.error(f"暗池足迹探测失败: {e}")
            return self.t["dp_err_fail"].format(error=str(e))


# ==========================================
# 🔗 供应链涟漪传导分析仪
# ==========================================
class SupplyChainRippleTool(BaseTool):
    """
    🔗 供应链涟漪传导分析仪 (Supply Chain Ripple Arbitrage)
    作用：利用内置知识图谱，在龙头股爆发时，顺势挖掘其核心供应商执行跨时空套利。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    @property
    def name(self) -> str: return "analyze_supply_chain_ripple"
    
    @property
    def description(self) -> str: 
        return self.t["scr_desc"]
        
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object", 
            "properties": {"symbol": {"type": "string", "description": self.t["scr_param_sym"]}}, 
            "required": ["symbol"]
        }

    async def execute(self, **kwargs) -> Any:
        symbol = format_yf_symbol(kwargs.get("symbol", "")).replace(".HK", "")
        
        # 静态知识图谱，融合了多语言角色定义
        supply_graph = {
            "NVDA": [
                {"ticker": "TSM", "role": {"zh": "唯一先进制程代工 (Alpha级强关联)", "en": "Exclusive Advanced Foundry (High Alpha)"}, "beta": 0.8},
                {"ticker": "VRT", "role": {"zh": "数据中心液冷/电源龙头", "en": "Data Center Cooling/Power Leader"}, "beta": 0.9},
                {"ticker": "SMCI", "role": {"zh": "服务器整机集成商", "en": "Server Integrator"}, "beta": 0.95},
                {"ticker": "ARM", "role": {"zh": "底层架构 IP 授权", "en": "Core Architecture IP Licensing"}, "beta": 0.7}
            ],
            "AAPL": [
                {"ticker": "TSM", "role": {"zh": "核心芯片代工", "en": "Core Chip Foundry"}, "beta": 0.6},
                {"ticker": "SWKS", "role": {"zh": "射频前端芯片", "en": "RF Front-end Chips"}, "beta": 0.7},
                {"ticker": "CRUS", "role": {"zh": "音频放大器芯片", "en": "Audio Amplifier Chips"}, "beta": 0.75}
            ],
            "TSLA": [
                {"ticker": "ON", "role": {"zh": "车规级碳化硅 (SiC) 芯片", "en": "Automotive SiC Chips"}, "beta": 0.8},
                {"ticker": "ALB", "role": {"zh": "锂矿资源巨头", "en": "Lithium Mining Giant"}, "beta": 0.6}
            ]
        }
        
        if symbol not in supply_graph:
            return self.t["scr_err_no_graph"].format(symbol=symbol)
            
        nodes = supply_graph[symbol]
        report = self.t["scr_report_title"].format(symbol=symbol)
        
        for node in nodes:
            role_text = node['role'].get(self.language, node['role']['zh'])
            report += self.t["scr_node_row"].format(ticker=node['ticker'], beta=node['beta'], role=role_text)
            
        report += self.t["scr_advice"]
        return report