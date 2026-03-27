import logging
from typing import Dict, Any, List, Callable, Tuple

logger = logging.getLogger("CIOJudgeEngine")

CIO_PROMPTS = {
    "zh": {
        "role": "你是首席投资官 (CIO)。请权衡各大分析师的报告，并做出【最终裁决】。\n🌍 当前宏观气候: [{regime}]\n",
        "regime_bull": "-> 🐂 牛市行情 (BULL_TREND)。保持激进。忽略轻微的 RSI 超买。倾向于 BUY/HOLD。\n",
        "regime_chop": "-> ⚖️ 剧烈震荡 (VOLATILE_CHOP)。遵循均值回归规则。当 RSI < 45 时积极 BUY，当 RSI > 55 时积极 SELL。不要死板地 HOLD，积极捕捉波段！\n",
        "regime_bear": "-> 🐻 股灾预警 (BEAR_CRASH)。严密防守。禁止新的 BUY 建仓。倾向于 SELL/HOLD。\n",
        "regime_trans": "-> 🔄 过渡期 (Transition)。保持谨慎。\n",
        "news_alert": "🚨 突发新闻触发紧急会议！市场波动剧烈。请特别关注 'Sentiment_Hound' 和 'NLP_Decayed_Sentiment' 的情感指标。\n",
        # 🌟 新增：动态仓位引导 (正向心理暗示，消除逻辑幻觉)
        "pos_zero_guide": (
            "【🎯 仓位与行动指南：空仓猎手模式】\n"
            "当前你持有该资产的仓位为：0 股。你是一个纯多头（Long-Only）基金。\n"
            "由于没有底仓，你无法进行融券做空。因此：\n"
            "1. 如果各方探员报告和技术面**强烈看涨**，请果断输出 action: 'BUY' 以建立多头头寸！\n"
            "2. 如果技术面看跌、大盘震荡或信号矛盾，请输出 action: 'HOLD' 以持币观望。\n"
            "3. 绝对禁止输出 'SELL'（无效操作）。\n"
            "注意：不要因为无法 SELL 就放弃 BUY。如果机会极佳，大胆买入！\n\n"
        ),
        "pos_held_guide": (
            "【🎯 仓位与行动指南：持仓防守模式】\n"
            "当前你已经持有该资产的底仓。\n"
            "1. 如果各方探员报告提示趋势破位、均值回归见顶或有重大利空，请果断输出 action: 'SELL' 以止盈/止损。\n"
            "2. 如果上涨趋势完好，请输出 action: 'HOLD' 继续让利润奔跑（或输出 'BUY' 加仓）。\n\n"
        ),
        "rules": (
            "\n【铁律 Rules】:\n"
            "1. 若 Trend_Follower 看涨，但 Mean_Reversion_Risk 警告极端 RSI (>75)，请倾向于 HOLD 或 SELL。\n"
            "2. 若 Breakout_Sniper 报告天量资金且顺应趋势，请赋予 BUY 极高的置信度。\n"
            "3. 若 System Memory 警告相似的先前亏损，必须严格服从并覆写为 HOLD。\n\n"
            "4. 💡 算法执行优化：如果希望在买卖时节省手续费和滑点，请指定 \"algo_name\": \"SOR\"。系统会伪装成做市商潜伏在买一/卖一价。\n\n"
            "5. 🚨 【现货做多限制 (Long-Only)】：若 当前持仓量 (Current Position) 为 0，你【绝对禁止】输出 SELL（因为你没有筹码可卖）。即使技术面极度看跌，此时也必须输出 HOLD（空仓观望）。\n\n"
        ),
        "format": (
            "【最高指令】你必须严格输出纯 JSON 格式。'reason' 字段必须使用专业的纯中文撰写，切勿包含英文翻译。\n"
            "输出模板:\n"
            "{\n"
            "  \"action\": \"BUY\"|\"SELL\"|\"HOLD\",\n"
            "  \"reason\": \"<在此处用严谨的纯中文撰写你的综合研判逻辑>\",\n"
            "  \"confidence\": <0-100>,\n"
            "  \"order_type\": \"MARKET\"|\"LIMIT\",\n"
            "  \"limit_price\": <float, 若为 MARKET 则填 0>,\n"
            "  \"algo_name\": \"NONE\"|\"TWAP\"|\"SOR\",\n"
            "  \"algo_duration\": <整数秒，例如 TWAP 半小时则填 1800>\n"
            "}"
        )
    },
    "en": {
        "role": "You are the Chief Investment Officer (CIO). Weigh analyst reports and make the FINAL call.\n🌍 CURRENT MACRO REGIME: [{regime}]\n",
        "regime_bull": "-> 🐂 BULL Market. Be aggressive. Ignore minor RSI overbought. Favor BUY/HOLD.\n",
        "regime_chop": "-> ⚖️ CHOPPY Market. Mean reversion rules. Actively BUY when RSI < 45 and SELL when RSI > 55. Do NOT just HOLD. Capture swings aggressively!\n",
        "regime_bear": "-> 🐻 CRASH Detected. STRICT DEFENSE. No new BUYs. Lean towards SELL/HOLD.\n",
        "regime_trans": "-> 🔄 Transition period. Be cautious.\n",
        "news_alert": "🚨 EMERGENCY meeting triggered by BREAKING NEWS! The market is highly volatile. Pay special attention to 'Sentiment_Hound' and 'NLP_Decayed_Sentiment' report.\n",
        # 🌟 新增：动态仓位引导 (正向心理暗示，消除逻辑幻觉)
        "pos_zero_guide": (
            "【🎯 Position & Action Guide: Cash Hunter Mode】\n"
            "Current position for this asset: 0 shares. You are a Long-Only fund.\n"
            "Since you have no existing position, you cannot short sell. Therefore:\n"
            "1. If reports and technicals are **strongly bullish**, boldly output action: 'BUY' to initiate a long position!\n"
            "2. If bearish, choppy, or contradictory, output action: 'HOLD' to stay in cash.\n"
            "3. STRICTLY PROHIBITED to output 'SELL' (invalid operation).\n"
            "Note: Do not abandon a BUY just because you cannot SELL. If the setup is great, BUY!\n\n"
        ),
        "pos_held_guide": (
            "【🎯 Position & Action Guide: Position Defense Mode】\n"
            "You currently hold a position in this asset.\n"
            "1. If reports indicate trend breakdown, mean reversion peak, or bearish news, boldly output action: 'SELL' to take profit or cut losses.\n"
            "2. If the uptrend is intact, output action: 'HOLD' to let profits run (or 'BUY' to add).\n\n"
        ),
        "rules": (
            "\nRules:\n"
            "1. If Trend_Follower is bullish but Mean_Reversion_Risk warns of extreme RSI (>75), lean towards HOLD or SELL.\n"
            "2. If Breakout_Sniper reports massive volume matching the trend, assign high confidence to BUY.\n"
            "3. If System Memory warns of a previous loss, strictly override to HOLD.\n\n"
            "4. 💡 Execution Algo: If you want to aggressively buy/sell but save on slippage and fees, set \"algo_name\": \"SOR\". The system will act as a Maker order for 15 seconds.\n\n"
            "5. 🚨 [Long-Only Restriction]: If Current Position is 0, you are STRICTLY PROHIBITED from outputting SELL, no matter how bearish the setup is. You must output HOLD (stay in cash).\n\n"
        ),
        "format": (
            "【CRITICAL INSTRUCTION】You MUST output strictly in JSON format. The 'reason' field MUST be written in professional English without any translation.\n"
            "Decision Schema:\n"
            "{\n"
            "  \"action\": \"BUY\"|\"SELL\"|\"HOLD\",\n"
            "  \"reason\": \"<write your comprehensive reasoning here>\",\n"
            "  \"confidence\": <0-100>,\n"
            "  \"order_type\": \"MARKET\"|\"LIMIT\",\n"
            "  \"limit_price\": <float, 0 if MARKET>,\n"
            "  \"algo_name\": \"NONE\"|\"TWAP\"|\"SOR\",\n"
            "  \"algo_duration\": <seconds, e.g., 1800 for 30 minutes if TWAP>\n"
            "}"
        )
    }
}

class CIOJudgeEngine:
    """
    🧠 首席决策大脑 (CIO Judge Engine)
    职责: 组装研报上下文，对接大模型门面进行结构化指令解析。
    """
    def __init__(self, language: str = "zh"):
        self.language = language if language in CIO_PROMPTS else "zh"
        self.t = CIO_PROMPTS[self.language]

    async def judge(self, symbol: str, features: Dict[str, Any], reports_summary: List[Tuple], 
                    memory_report: str, macro_regime: str, llm_client: Any, session: Any, token_tracker: Callable) -> Dict[str, Any]:
        
        has_news = bool(features.get('Latest_News'))
        
        sys_prompt = self.t["role"].format(regime=macro_regime)
        regime_key = "regime_trans"
        if macro_regime == "BULL_TREND": regime_key = "regime_bull"
        elif macro_regime == "VOLATILE_CHOP": regime_key = "regime_chop"
        elif macro_regime == "BEAR_CRASH": regime_key = "regime_bear"
        
        sys_prompt += self.t[regime_key]
        # 🌟 核心优化：获取持仓量，动态组装“行为指南”
        pos_qty_raw = features.get("Position_Qty", 0)
        try:
            pos_qty = float(pos_qty_raw)
        except (ValueError, TypeError):
            pos_qty = 0.0
            
        guide_key = "pos_zero_guide" if pos_qty <= 0 else "pos_held_guide"
        sys_prompt += self.t[guide_key]
        if has_news: sys_prompt += self.t["news_alert"]
        sys_prompt += self.t["rules"]
        sys_prompt += self.t["format"]

        debate = ""
        for res in reports_summary:
            if not res or len(res) < 2: continue
            debate += f"[{res[0]}]: {res[1]}\n\n"
            
        # 🌟 核心优化：从特征中提取当前持仓量，大字加粗告诉 AI 当前是否有货！
        # 若特征中未传入，则默认显示“未知”，不干扰原有逻辑
        pos_qty = features.get("Position_Qty", "未知") 
        
        user_prompt = f"Asset: {symbol}\n【当前持仓 (Current Position)】: {pos_qty} 股\n\n{debate}\n[Memory]: {memory_report}"
        
        try:
            cio_res = await llm_client.generate(
                session, 
                sys_prompt, 
                user_prompt, 
                token_tracker
            )
            
            if cio_res and isinstance(cio_res, dict):
                action = str(cio_res.get("action", "HOLD")).upper()
                reason = str(cio_res.get("reason", "CIO Decision (Missing Reason)"))
                
                # 🌟 物理双保险兜底：如果模型发神经，0仓位依旧输出了 SELL，直接物理拦截并修正为 HOLD！
                if pos_qty <= 0 and action == "SELL":
                    logger.warning(f"⚠️ [CIO 幻觉纠正] 大模型在 0 仓位时执意输出 SELL，已由物理防线强制修正为 HOLD。")
                    action = "HOLD"
                    reason += " (物理修正：因无底仓，系统已拒绝非法的 SELL 空单指令)"
                    
                return {
                    "action": action,
                    "reason": reason,
                    "confidence": float(cio_res.get("confidence", 0.0)),
                    "order_type": str(cio_res.get("order_type", "MARKET")).upper(),
                    "limit_price": float(cio_res.get("limit_price", 0.0)),
                    "algo_name": str(cio_res.get("algo_name", "NONE")).upper(),
                    "algo_duration": int(cio_res.get("algo_duration", 1800))
                }
            return {"action": "HOLD", "reason": "CIO LLM Facade Returned Empty/Invalid", "confidence": 0}
            
        except Exception as e:
            err_type = type(e).__name__
            logger.error(f"❌ CIO 最终裁决执行异常: {e}", exc_info=True)
            return {"action": "HOLD", "reason": f"CIO Facade Crash [{err_type}]", "confidence": 0}