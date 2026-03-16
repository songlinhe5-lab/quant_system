import json
import logging
import aiohttp
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, Tuple

from src.core.agentic_tools import ToolRegistry

logger = logging.getLogger("Agents")

class BaseAgent(ABC):
    """
    赛博华尔街：智能体基类 (The DNA of all Agents)
    """
    def __init__(self, name: str, weight: float, temperature: float, veto_power: bool = False):
        self.name = name
        self.weight = weight
        self.temperature = temperature
        self.veto_power = veto_power

    @abstractmethod
    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        """
        幕僚长判定函数：根据当前特征，该 Agent 是否需要被唤醒参会？
        (必须是纯同步的高速判定逻辑，返回 True 唤醒)
        """
        pass

    @abstractmethod
    def get_system_prompt(self) -> str:
        """
        返回该 Agent 的专属人设与分析指令
        """
        pass

    async def analyze(self, symbol: str, features: Dict[str, Any], api_url: str, api_key: str, model_name: str, session: aiohttp.ClientSession, tool_registry: Optional[ToolRegistry] = None) -> tuple:
        """
        执行推理，返回 (Agent名字, 分析报告, 意图)
        """
        system_prompt = self.get_system_prompt()
        user_prompt = f"Target Asset: {symbol}\nMarket Features: {json.dumps(features, indent=2)}"
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        
        # 🌟 核心修复：ReAct 循环上限从 3 提升至 6。
        # 彻底解决日志中由于勤奋的探员连续调用 3 个以上的工具而被强制打断返回 Error 的问题！
        max_turns = 6
        for turn in range(max_turns):
            payload = {
                "model": model_name,
                "messages": messages,
                "temperature": self.temperature,
            }
            # 如果幕僚长下发了武器库，则向大模型暴露工具
            if tool_registry:
                schemas = tool_registry.get_all_tool_schemas()
                if schemas:
                    payload["tools"] = schemas
                    payload["tool_choice"] = "auto"

            try:
                async with session.post(api_url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                    if resp.status != 200:
                        err_msg = await resp.text()
                        return self.name, f"Error: HTTP {resp.status} - {err_msg}"
                        
                    data = await resp.json()
                    response_msg = data["choices"][0]["message"]
                    
                    # 侦测到 AI 想要使用工具 (Act)
                    if response_msg.get("tool_calls"):
                        # 确保有 tool_registry 才能执行工具
                        if not tool_registry:
                            logger.warning(f"⚠️ [{self.name}] AI 请求使用工具，但未提供 tool_registry")
                            messages.append({
                                "role": "system",
                                "content": "Error: Tool execution is not available in this session."
                            })
                            continue
                            
                        messages.append(response_msg) # 将 AI 的请求加入对话上下文
                        for tool_call in response_msg["tool_calls"]:
                            function_name = tool_call["function"]["name"]
                            try:
                                arguments = json.loads(tool_call["function"]["arguments"])
                            except json.JSONDecodeError:
                                arguments = {}
                            
                            logger.info(f"🛠️ [{self.name}] 发起工具调用：{function_name} {arguments}")
                            result = await tool_registry.execute_tool(function_name, arguments)
                            
                            # 将工具的物理执行结果返还给 AI (Observe)
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tool_call["id"],
                                "name": function_name,
                                "content": str(result)
                            })
                        continue # 直接进入下一回合思考
                        
                    # 没有工具调用，说明得出了最终报告 (Final Output)
                    report = response_msg.get("content", "").strip()
                    logger.debug(f"🗣️ [{self.name}] 发言完毕。")
                    return self.name, report
                    
            except Exception as e:
                return self.name, f"Network/ReAct Error: {str(e)}"
                
        return self.name, "Error: ReAct Max Turns Reached (思考过载)"