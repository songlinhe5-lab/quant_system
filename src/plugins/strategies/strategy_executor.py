import json
import logging
import aiohttp
from typing import Dict, Any, Optional, Tuple, Callable

from src.core.agentic_tools import ToolRegistry
from src.plugins.strategies.agents.base_agent import BaseAgent

logger = logging.getLogger("StrategyExecutor")

class StrategyExecutor:
    """
    🤖 决策处理与智能体推理执行引擎 (The Brain's Engine)
    职责：
    1. 剥离 BaseAgent 中的网络请求，集中管理 ReAct 推理循环。
    2. 强制中文输出环境，防范大模型语言漂移。
    3. 对接外部 ToolRegistry，实现沙盒化安全的函数调用。
    """

    @staticmethod
    async def run_agent(
        agent: BaseAgent, 
        symbol: str, 
        features: Dict[str, Any], 
        api_url: str, 
        api_key: str, 
        model_name: str, 
        session: aiohttp.ClientSession, 
        tool_registry: Optional[ToolRegistry] = None,
        token_tracker: Optional[Callable[[int, int, str], None]] = None
    ) -> Tuple[str, str, Optional[Dict[str, Any]]]:
        """
        核心异步运行时：承载单个探员的思维脉络。
        """
        system_prompt = agent.get_system_prompt()
        
        # 🌟 强制中文输出指令全局注入
        chinese_force_instr = (
            "\n\n【绝对指令】"
            "\n1. 请务必使用专业、严密且地道的中文（简体）进行逻辑推理和撰写最终报告。"
            "\n2. 即使外部工具（Tools）返回的结果是英文，你也必须将其核心要点翻译成中文并纳入分析。"
            "\n3. 禁止输出任何英文报告内容。"
        )
        system_prompt += chinese_force_instr
        
        user_prompt = f"Target Asset: {symbol}\nMarket Features: {json.dumps(features, indent=2)}"
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        
        # 🌟 ReAct 多轮推演引擎，解决连环请求
        max_turns = 6
        for turn in range(max_turns):
            payload = {
                "model": model_name,
                "messages": messages,
                "temperature": agent.temperature,
            }
            
            # 严格过滤 ToolRegistry 中的 Schema，只把该探员白名单里的武器喂给大模型
            if tool_registry and agent.allowed_tools:
                schemas = tool_registry.get_all_tool_schemas()
                filtered_schemas = [s for s in schemas if s["function"]["name"] in agent.allowed_tools]
                if filtered_schemas:
                    payload["tools"] = filtered_schemas
                    payload["tool_choice"] = "auto"

            try:
                async with session.post(api_url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                    if resp.status != 200:
                        err_msg = await resp.text()
                        return agent.name, f"错误: 接口响应异常 {resp.status} - {err_msg}", None
                        
                    data = await resp.json()
                    
                    # 🌟 精准捕获并回调 Token 物理开销
                    if token_tracker:
                        usage = data.get("usage", {})
                        p_tokens = usage.get("prompt_tokens", 0)
                        c_tokens = usage.get("completion_tokens", 0)
                        if p_tokens > 0 or c_tokens > 0:
                            token_tracker(p_tokens, c_tokens, model_name)
                            
                    response_msg = data["choices"][0]["message"]
                    
                    # 侦测到 AI 想要使用工具 (Act)
                    if response_msg.get("tool_calls"):
                        if not tool_registry:
                            logger.warning(f"⚠️ [{agent.name}] AI 请求使用工具，但未提供 tool_registry")
                            messages.append({
                                "role": "system",
                                "content": "Error: Tool execution is not available in this session."
                            })
                            continue
                            
                        messages.append(response_msg) 
                        for tool_call in response_msg["tool_calls"]:
                            function_name = tool_call["function"]["name"]
                            
                            # 🛡️ 物理级双重防御：防止大模型幻觉编造出不属于它的函数名
                            if function_name not in agent.allowed_tools:
                                messages.append({
                                    "role": "tool", "tool_call_id": tool_call["id"], "name": function_name,
                                    "content": f"Error: Permission Denied. Tool '{function_name}' is not authorized for {agent.name}."
                                })
                                continue
                            
                            try:
                                arguments = json.loads(tool_call["function"]["arguments"])
                            except json.JSONDecodeError:
                                arguments = {}
                            
                            logger.info(f"🛠️ [{agent.name}] 发起工具调用：{function_name} {arguments}")
                            result = await tool_registry.execute_tool(function_name, arguments)
                            
                            # 🌟 将工具的物理执行结果返还给 AI (Observe)。因底层已转 Json，此处绝对安全。
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tool_call["id"],
                                "name": function_name,
                                "content": str(result) 
                            })
                        continue 
                        
                    # 没有工具调用，说明得出了最终报告 (Final Output)
                    report = response_msg.get("content", "").strip()
                    logger.debug(f"🗣️ [{agent.name}] 推理与报告生成完毕。")
                    
                    # 🌟 触发意图解析钩子 (如提取黑客探员的睡眠任务等)
                    intent = agent.parse_intent(report, features)
                    
                    return agent.name, report, intent
                    
            except Exception as e:
                return agent.name, f"网络推理异常: {str(e)}", None
                
        return agent.name, "错误: 推理回合达到上限 (思考过载)", None