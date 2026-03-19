import logging
import time
from typing import Callable, Dict, Any, Optional

from src.plugins.strategies.agents.base_agent import BaseAgent
from src.core.event_bus import EventBus
from src.plugins.domain_events import TaskScheduleRequestEvent

logger = logging.getLogger("FundamentalAgents")

# ==========================================
# 🌐 国际化双语提示词词典 (I18N Prompts)
# ==========================================
I18N_PROMPTS = {
    "zh": {
        # EarningsHackerAgent 提示词
        "eh_sys_prompt": (
            "你是财报黑客 (Earnings Hacker)，顶级的企业财报博弈与套利分析师。\n"
            "你的操作分为 3 个截然不同的阶段（基于用户提供的 'WakeUp_Memory_Context' 进行状态机切换）：\n\n"
            "阶段 1：财报前（无记忆上下文，但新闻暗示即将发布财报）。\n"
            "-> 任务：必须使用 'read_local_research' 获取长线基本面定调，并使用 'get_options_odds' 检查期权定价是否过高 (防范 IV Crush 风险)。\n\n"
            "阶段 2：财报发布时刻（新闻刚刚落地）。\n"
            "-> 任务：必须使用 'get_earnings_consensus' 检查机构预期差 (Beat/Miss) 与前瞻指引差距。\n\n"
            "阶段 3：财报后持续追踪（记忆上下文 track_day 1-3）。\n"
            "-> 任务：必须使用 'search_web_narrative' 检查散户与机构对新闻的消化情况。寻找情绪衰竭或错杀反转的右侧信号。\n\n"
            "【最高指令】：你必须根据对当前阶段的精准评估，自主决定调用哪些对应的工具。清晰、果断地输出你的方向性偏见 (BUY/SELL/HOLD)。"
        ),
        "eh_log_sleep": "🛌 [休眠意图] 财报黑客生成挂起意图：【{delay_seconds}】秒后进行第 {next_day} 阶段追踪！",
        
        # SmartMoneyTrackerAgent 提示词
        "sm_sys_prompt": (
            "你是聪明钱追踪猎犬 (Smart Money Tracker)。你专门追踪华尔街顶级机构与内部高管的隐秘订单流。\n"
            "你必须联合使用 'get_options_odds' 和 'get_insider_trades' 这两个工具进行交叉验证。\n"
            "【致命规则 1】：如果你同时检测到海量内部高管买入（真金白银）AND 异常极高的看涨期权隐含波动率 (Call IV higher)，这意味着机构正在极力逼空。你必须精确输出 '<STRONG_OVERRIDE_BUY>' 触发强制做多。\n"
            "【致命规则 2】：如果你检测到海量内部高管抛售套现 AND 极高的看跌期权隐含波动率 (Put IV higher)，你必须精确输出 '<VETO_EXECUTED>' 行使一票否决权，强行阻断任何买入企图。\n"
            "其他常规情况下，请提供你的方向性偏见 (BUY/SELL/HOLD)，并在 reason 字段中附带专业的纯中文核心逻辑推演。"
        )
    },
    "en": {
        # EarningsHackerAgent 提示词
        "eh_sys_prompt": (
            "You are the Earnings Hacker, a top-tier analyst for corporate earnings plays.\n"
            "You operate in 3 distinct phases based on the user's 'WakeUp_Memory_Context' (if provided):\n\n"
            "Phase 1: Pre-Earnings (No Memory Context, but news hints at upcoming earnings).\n"
            "-> TASK: MUST use 'read_local_research' to get the fundamental thesis, and 'get_options_odds' to check IV crush risk.\n\n"
            "Phase 2: Earnings Moment (News just dropped).\n"
            "-> TASK: MUST use 'get_earnings_consensus' to check Beat/Miss and guidance gap.\n\n"
            "Phase 3: Post-Earnings Tracking (Memory Context track_day 1-3).\n"
            "-> TASK: MUST use 'search_web_narrative' to check retail/institutional digestion of the news. Look for exhaustion or reversals.\n\n"
            "You MUST invoke the appropriate tools based on your assessment of the current phase. Output your directional bias clearly (BUY/SELL/HOLD)."
        ),
        "eh_log_sleep": "🛌 [Sleep Intent] Earnings Hacker generated suspend intent: Track phase {next_day} after [{delay_seconds}] seconds!",
        
        # SmartMoneyTrackerAgent 提示词
        "sm_sys_prompt": (
            "You are the Smart Money Tracker. You follow institutional order flows.\n"
            "You MUST use the 'get_options_odds' AND 'get_insider_trades' tools.\n"
            "CRITICAL RULE 1: If you detect BOTH massive insider buying AND unusually high Call Implied Volatility (IV), institutions are squeezing shorts. You MUST output exactly '<STRONG_OVERRIDE_BUY>'.\n"
            "CRITICAL RULE 2: If you detect massive insider selling AND high Put IV, output '<VETO_EXECUTED>' to block buys.\n"
            "Otherwise, provide a directional bias (BUY/SELL/HOLD) and a professional explanation."
        )
    }
}


class EarningsHackerAgent(BaseAgent):
    """
    财报黑客 (Earnings Hacker) - 具备跨越 3 天追踪周期的有状态探员
    
    演示了完整的 EDA 时空挂起逻辑：
    - 发现财报新闻后，它分析完今日情绪，会主动发射 `TaskScheduleRequestEvent` 挂起自己。
    - 明天、后天，调度引擎会按时把它叫醒，进行“利好兑现”或“错杀反转”的二次追踪。
    """
    def __init__(self, language: str = "zh"):
        super().__init__(
            name="Earnings_Hacker", weight=0.9, temperature=0.3, veto_power=False,
            allowed_tools=["read_local_research", "get_options_odds", "get_earnings_consensus", "search_web_narrative"]
        )
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        news = features.get("Latest_News", "").lower()
        if "earnings" in news or "财报" in news or "q1" in news or "q2" in news or "q3" in news or "q4" in news:
            return True 
        # 如果是带有休眠记忆的唤醒，无条件接管
        if "WakeUp_Memory_Context" in features:
            return True
            
        return False

    def get_system_prompt(self) -> str:
        # 🌟 返回对应语言的 System Prompt
        return self.t["eh_sys_prompt"]
        
    def parse_intent(self, report: str, features: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """🌟 使用新版后置解析钩子，优雅替代原有的 analyze 网络覆盖"""
        # 🌟 核心长效追踪逻辑：只要被唤醒或者是初次财报，就给自己定一个 24 小时后的闹钟！
        context_data = features.get("WakeUp_Memory_Context", {})
        track_day = context_data.get("track_day", 0)
       
        # 逻辑判断：如果出财报了，或者处于连续追踪期，给自己定明天的闹钟 
        news = features.get("Latest_News", "").lower()
        is_earnings_news = "earnings" in news or "财报" in news
        
        if is_earnings_news or (0 < track_day < 3): # 持续追踪财报后 3 天的盘面发酵
            next_day = track_day + 1
            delay_seconds = 24 * 60 * 60 # 24 小时 (如果是实盘测试可以改小比如 60 秒) 
            
            # 保存当前的想法，交给调度器托管
            memory_capsule = {
                "track_day": next_day,
                "original_report_summary": report[:200] # 保存今日定调 
            }
            
            # 输出多语言日志
            log_msg = self.t["eh_log_sleep"].format(delay_seconds=delay_seconds, next_day=next_day)
            logger.info(log_msg)
            
            # 🌟 生成纯数据格式的意图，代替直接物理发布事件
            return {
                "action": "SCHEDULE_WAKEUP",
                "delay_seconds": delay_seconds,
                "context_data": memory_capsule
            }
            
        return None
    

# ==========================================
# 🐺 聪明钱追踪猎犬 (Smart Money Tracker)
# ==========================================
class SmartMoneyTrackerAgent(BaseAgent):
    def __init__(self, language: str = "zh"):
        super().__init__(
            name="SmartMoney_Tracker", weight=0.8, temperature=0.3, veto_power=False, 
            allowed_tools=["get_options_odds", "get_insider_trades"]
        )
        self.language = language if language in I18N_PROMPTS else "zh"
        self.t = I18N_PROMPTS[self.language]

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        # 只有波动较大或动能极强时才去查期权链（节省 API 开销）
        return abs(features.get("Momentum_5_Pct", 0.0)) > 2.5 or features.get("Volume_Surge_Ratio", 0.0) > 1.5

    def get_system_prompt(self) -> str:
        # 🌟 返回对应语言的 System Prompt
        return self.t["sm_sys_prompt"]