import logging
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional

logger = logging.getLogger("Agents")

class BaseAgent(ABC):
    """
    赛博华尔街：智能体基类 (The DNA of all Agents)
    🌟 终极瘦身：彻底剥离网络请求与 ReAct 循环，仅保留纯粹的“人格特征”与“特征判定”。
    """
    def __init__(self, name: str, weight: float, temperature: float, veto_power: bool = False, allowed_tools: Optional[List[str]] = None):
        self.name = name
        self.weight = weight
        self.temperature = temperature
        self.veto_power = veto_power
        self.allowed_tools = allowed_tools or []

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

    def parse_intent(self, report: str, features: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        [后置解析钩子]：在执行器生成最终报告后，允许高级探员对报告或上下文进行解析，
        提取并返回特定的结构化意图（如要求挂起休眠、定时唤醒等）。默认返回 None。
        """
        return None

# import json
# import logging
# import time
# import aiohttp
# from abc import ABC, abstractmethod
# from typing import Callable, Dict, Any, List, Optional, Tuple

# from src.plugins.domain_events import AITokenUsageEvent
# from src.core.agentic_tools import ToolRegistry

# logger = logging.getLogger("Agents")

# class BaseAgent(ABC):
#     """
#     赛博华尔街：智能体基类 (The DNA of all Agents)
#     """
#     def __init__(self, name: str, weight: float, temperature: float, veto_power: bool = False, allowed_tools: Optional[List[str]] = None):
#         self.name = name
#         self.weight = weight
#         self.temperature = temperature
#         self.veto_power = veto_power
#         # 🌟 核心修复：定义该探员专属的武器白名单，默认为空（不准使用任何外部工具）
#         self.allowed_tools = allowed_tools or []

#     @abstractmethod
#     def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
#         """
#         幕僚长判定函数：根据当前特征，该 Agent 是否需要被唤醒参会？
#         (必须是纯同步的高速判定逻辑，返回 True 唤醒)
#         """
#         pass

#     @abstractmethod
#     def get_system_prompt(self) -> str:
#         """
#         返回该 Agent 的专属人设与分析指令
#         """
#         pass

#     async def analyze(self, symbol: str, features: Dict[str, Any], api_url: str, api_key: str, model_name: str, session: aiohttp.ClientSession, tool_registry: Optional[ToolRegistry] = None, token_tracker: Optional[Callable[[int, int, str], None]] = None) -> tuple:
#         """
#         执行推理，返回 (Agent名字, 分析报告, 意图)
#         """
#         system_prompt = self.get_system_prompt()
        
#         # 🌟 核心改进：强制中文输出指令注入
#         # 通过在 System Prompt 末尾追加强力约束，确保大模型在 ReAct 思考过程和最终报告中均使用母语级中文。
#         chinese_force_instr = (
#             "\n\n【绝对指令】"
#             "\n1. 请务必使用专业、严密且地道的中文（简体）进行逻辑推理和撰写最终报告。"
#             "\n2. 即使外部工具（Tools）返回的结果是英文，你也必须将其核心要点翻译成中文并纳入分析。"
#             "\n3. 禁止输出任何英文报告内容。"
#         )
#         system_prompt += chinese_force_instr
        
#         user_prompt = f"Target Asset: {symbol}\nMarket Features: {json.dumps(features, indent=2)}"
        
#         messages = [
#             {"role": "system", "content": system_prompt},
#             {"role": "user", "content": user_prompt}
#         ]
#         headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        
#         # 🌟 核心修复：ReAct 循环上限从 3 提升至 6。
#         # 彻底解决日志中由于勤奋的探员连续调用 3 个以上的工具而被强制打断返回 Error 的问题！
#         max_turns = 6
#         for turn in range(max_turns):
#             payload = {
#                 "model": model_name,
#                 "messages": messages,
#                 "temperature": self.temperature,
#             }
            
#             # 🌟 核心修复：严格过滤 ToolRegistry 中的 Schema。只把白名单里的武器喂给当前的大模型！
#             if tool_registry and self.allowed_tools:
#                 schemas = tool_registry.get_all_tool_schemas()
#                 filtered_schemas = [s for s in schemas if s["function"]["name"] in self.allowed_tools]
#                 if filtered_schemas:
#                     payload["tools"] = filtered_schemas
#                     payload["tool_choice"] = "auto"

#             try:
#                 async with session.post(api_url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=20)) as resp:
#                     if resp.status != 200:
#                         err_msg = await resp.text()
#                         return self.name, f"Error: HTTP {resp.status} - {err_msg}"
                        
#                     data = await resp.json()
#                     # 🌟 核心改造：使用 Callback 回调机制，彻底解耦 EventBus 和 领域事件
#                     if token_tracker:
#                         usage = data.get("usage", {})
#                         p_tokens = usage.get("prompt_tokens", 0)
#                         c_tokens = usage.get("completion_tokens", 0)
#                         if p_tokens > 0 or c_tokens > 0:
#                             token_tracker(p_tokens, c_tokens, model_name)
#                     response_msg = data["choices"][0]["message"]
                    
#                     # 侦测到 AI 想要使用工具 (Act)
#                     if response_msg.get("tool_calls"):
#                         # 确保有 tool_registry 才能执行工具
#                         if not tool_registry:
#                             logger.warning(f"⚠️ [{self.name}] AI 请求使用工具，但未提供 tool_registry")
#                             messages.append({
#                                 "role": "system",
#                                 "content": "Error: Tool execution is not available in this session."
#                             })
#                             continue
                            
#                         messages.append(response_msg) # 将 AI 的请求加入对话上下文
#                         for tool_call in response_msg["tool_calls"]:
#                             function_name = tool_call["function"]["name"]
                            
#                             # 🛡️ 物理级双重防御：防止大模型幻觉编造出不属于它的函数名
#                             if function_name not in self.allowed_tools:
#                                 messages.append({
#                                     "role": "tool", "tool_call_id": tool_call["id"], "name": function_name,
#                                     "content": f"Error: Permission Denied. Tool '{function_name}' is not authorized for {self.name}."
#                                 })
#                                 continue
                            
#                             try:
#                                 arguments = json.loads(tool_call["function"]["arguments"])
#                             except json.JSONDecodeError:
#                                 arguments = {}
                            
#                             logger.info(f"🛠️ [{self.name}] 发起工具调用：{function_name} {arguments}")
#                             result = await tool_registry.execute_tool(function_name, arguments)
                            
#                             # 将工具的物理执行结果返还给 AI (Observe)
#                             messages.append({
#                                 "role": "tool",
#                                 "tool_call_id": tool_call["id"],
#                                 "name": function_name,
#                                 "content": str(result)
#                             })
#                         continue # 直接进入下一回合思考
                        
#                     # 没有工具调用，说明得出了最终报告 (Final Output)
#                     report = response_msg.get("content", "").strip()
#                     logger.debug(f"🗣️ [{self.name}] 发言完毕。")
#                     return self.name, report
                    
#             except Exception as e:
#                 return self.name, f"Network/ReAct Error: {str(e)}"
                
#         return self.name, "Error: ReAct Max Turns Reached (思考过载)"