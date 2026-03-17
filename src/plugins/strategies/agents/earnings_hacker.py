import logging
import time
from typing import Dict, Any, Optional

from src.plugins.strategies.agents.base_agent import BaseAgent
from src.core.event_bus import EventBus
from src.plugins.domain_events import TaskScheduleRequestEvent

logger = logging.getLogger("EarningsHacker")

class EarningsHackerAgent(BaseAgent):
    """
    财报黑客 (Earnings Hacker) - 具备跨越 3 天追踪周期的有状态探员
    
    演示了完整的 EDA 时空挂起逻辑：
    - 发现财报新闻后，它分析完今日情绪，会主动发射 `TaskScheduleRequestEvent` 挂起自己。
    - 明天、后天，调度引擎会按时把它叫醒，进行“利好兑现”或“错杀反转”的二次追踪。
    
    采用“意图返回 (Intent Return)” 模式向幕僚长申请资源。
    采用主动工具调用 (Function Calling)，根据财报不同阶段执行投研。
    """
    def __init__(self):
        super().__init__(
            name="Earnings_Hacker", weight=0.9, temperature=0.3, veto_power=False,
            allowed_tools=["read_local_research", "get_options_odds", "get_earnings_consensus", "search_web_narrative"]
        )

    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        news = features.get("Latest_News", "").lower()
        if "earnings" in news or "财报" in news or "q1" in news or "q3" in news:
            return True
            
        # 如果是带有休眠记忆的唤醒，无条件接管
        if "WakeUp_Memory_Context" in features:
            return True
            
        return False

    def get_system_prompt(self) -> str:
        return (
            "You are the Earnings Hacker, a top-tier analyst for corporate earnings plays.\n"
            "You operate in 3 distinct phases based on the user's 'WakeUp_Memory_Context' (if provided):\n\n"
            "Phase 1: Pre-Earnings (No Memory Context, but news hints at upcoming earnings).\n"
            "-> TASK: MUST use 'read_local_research' to get the fundamental thesis, and 'get_options_odds' to check IV crush risk.\n\n"
            "Phase 2: Earnings Moment (News just dropped).\n"
            "-> TASK: MUST use 'get_earnings_consensus' to check Beat/Miss and guidance gap.\n\n"
            "Phase 3: Post-Earnings Tracking (Memory Context track_day 1-3).\n"
            "-> TASK: MUST use 'search_web_narrative' to check retail/institutional digestion of the news. Look for exhaustion or reversals.\n\n"
            "You MUST invoke the appropriate tools based on your assessment of the current phase. Output your directional bias clearly (BUY/SELL/HOLD)."
        )

    # 拦截 BaseAgent 的 analyze 返回，注入挂起逻辑
    async def analyze(self, symbol: str, features: dict, api_url: str, api_key: str, model_name: str, session: Any, tool_registry: Optional[Any] = None, event_bus: Optional[Any] = None, source_plugin: str = "BaseAgent") -> tuple:
        # 先执行普通的大模型分析
        name, report = await super().analyze(symbol, features, api_url, api_key, model_name, session, tool_registry, event_bus, source_plugin)
        
        # 🌟 核心长效追踪逻辑：只要被唤醒或者是初次财报，就给自己定一个 24 小时后的闹钟！
        context_data = features.get("WakeUp_Memory_Context", {})
        track_day = context_data.get("track_day", 1)
        intent = None
        
        # 逻辑判断：如果出财报了，或者处于连续追踪期，给自己定明天的闹钟
        news = features.get("Latest_News", "").lower()
        is_earnings_news = "earnings" in news or "财报" in news
        
        if is_earnings_news or (0 < track_day < 3): # 持续追踪财报后 3 天的盘面发酵
            next_day = track_day + 1
            delay_seconds = 24 * 60 * 60  # 24 小时 (如果是实盘测试可以改小比如 60 秒)
            
            # 保存当前的想法，交给调度器托管
            memory_capsule = {
                "track_day": next_day,
                "original_report_summary": report[:200] # 保存今日定调
            }
            # 🌟 生成纯数据格式的意图，代替直接物理发布事件
            intent = {
                "action": "SCHEDULE_WAKEUP",
                "delay_seconds": delay_seconds,
                "context_data": memory_capsule
            }
            logger.info(f"🛌 [休眠注入] 财报黑客已请求系统：【{delay_seconds}】秒后唤醒我进行第 {next_day} 天复查！")

        return name, report, intent