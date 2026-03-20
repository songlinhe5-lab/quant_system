import logging
import asyncio
from typing import Dict, Any, List, Optional, Tuple, Callable

from src.plugins.strategies.strategy_executor import StrategyExecutor

logger = logging.getLogger("SwarmCoordinator")

class SwarmCoordinator:
    """
    🌊 探员集群调度器 (Swarm Coordinator)
    职责:
    1. 筛选并并发唤醒活跃探员。
    2. 收集探员独立选票 (Agent Votes) 供未来 RL 训练使用。
    3. 处理探员的独立日程调度意图及一票否决权拦截。
    4. 🌟 接入 RL 权重控制器，执行冰点休眠拦截，并将动态权重透传给 CIO 大脑。
    """
    def __init__(self, agents: List[Any], tool_registry: Any, weight_controller: Any = None):
        self.agents = agents
        self.tool_registry = tool_registry
        self.weight_controller = weight_controller # 🌟 新增：注入 RL 权重控制器

    async def conduct_meeting(self, symbol: str, features: Dict[str, Any], 
                              llm_client: Any, session: Any, token_tracker: Callable) -> Tuple[List, Dict, Optional[Dict], List]:
        """
        返回: (报告摘要列表, 原始选票字典, 一票否决决策, 调度意图事件参数)
        """
        active_agents = []
        agent_weights = {}
        
        for a in self.agents:
            if a.should_wake_up(symbol, features):
                # 🌟 RL 核心防线：向控制器查询该探员的实时话语权
                current_w = self.weight_controller.get_weight(a.name, getattr(a, 'weight', 0.8)) if self.weight_controller else getattr(a, 'weight', 0.8)
                
                if current_w > 0: # 权重 > 0 说明未被关禁闭
                    active_agents.append(a)
                    agent_weights[a.name] = current_w
                else:
                    # 拦截劣迹探员，极致节省算力
                    logger.warning(f"❄️ [{symbol}] 探员 {a.name} 处于冰点休眠期，已剥夺本次合议庭发言权。")

        if not active_agents:
            logger.warning(f"⚠️ [{symbol}] 没有专家接单，会议强制流会。")
            return [], {}, {"action": "HOLD", "reason": "No agent awakened", "confidence": 0}, []

        tasks: List[Any] = [
            StrategyExecutor.run_agent(
                agent=agent, symbol=symbol, features=features,
                llm_client=llm_client, session=session, tool_registry=self.tool_registry,
                token_tracker=lambda p, c, m, a=agent: token_tracker(a.name, m, p, c)
            )
            for agent in active_agents
        ]
        
        analyst_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        reports_summary = []
        agent_votes_payload = {}
        schedule_intents = []
        
        for result in analyst_results:
            if isinstance(result, Exception) or not isinstance(result, tuple): 
                continue
                
            if len(result) == 3:
                agent_name, report, intent = result
                if intent and intent.get("action") == "SCHEDULE_WAKEUP":
                    schedule_intents.append({
                        "agent_name": agent_name,
                        "symbol": symbol,
                        "delay_seconds": intent.get("delay_seconds", 86400),
                        "context_data": intent.get("context_data", {})
                    })
            elif len(result) == 2:
                agent_name, report = result
            else:
                continue
            
            # 🌟 必须将探员的原始选票存入 payload，以便盘后给 AgentPerformanceTracker (纪委) 审计打分！
            agent_votes_payload[agent_name] = str(report)
            
            # 越权拦截判定
            if "<VETO_EXECUTED>" in str(report).upper():
                clean = report.replace("<VETO_EXECUTED>", "").strip()
                logger.warning(f"🛑 [{agent_name}] 触发一票否决！")
                veto_dec = {"action": "HOLD", "reason": f"VETO by {agent_name}: {clean}", "confidence": 100}
                return reports_summary, agent_votes_payload, veto_dec, schedule_intents
                
            if "<STRONG_OVERRIDE_BUY>" in str(report).upper():
                clean = report.replace("<STRONG_OVERRIDE_BUY>", "").strip()
                logger.warning(f"🚀 [{agent_name}] 触发越权做多！")
                override_dec = {"action": "BUY", "reason": f"OVERRIDE BUY by {agent_name}: {clean}", "confidence": 95}
                return reports_summary, agent_votes_payload, override_dec, schedule_intents

            if "<STRONG_OVERRIDE_SELL>" in str(report).upper():
                clean = report.replace("<STRONG_OVERRIDE_SELL>", "").strip()
                logger.warning(f"💥 [{agent_name}] 触发越权做空！")
                override_dec = {"action": "SELL", "reason": f"OVERRIDE SELL by {agent_name}: {clean}", "confidence": 95}
                return reports_summary, agent_votes_payload, override_dec, schedule_intents
            
            # reports_summary.append(result)
            
            # 🌟 核心投喂 (Attention Hijacking)：
            # 将信誉权重直接贴在名字后面，利用大模型的 Attention 机制自然偏向高权重探员！
            w = agent_weights.get(agent_name, 0.8)
            reports_summary.append((f"{agent_name} (信誉权重: {w:.2f})", report))
            
        return reports_summary, agent_votes_payload, None, schedule_intents