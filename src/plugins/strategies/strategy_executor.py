import asyncio
import logging
import json
import aiohttp
from typing import Dict, Any, Tuple, Optional, Callable

# 引入核心基建注解
from src.plugins.strategies.agents.base_agent import BaseAgent
from src.core.agentic_tools import ToolRegistry
from src.core.llm.base_provider import BaseLLMProvider

logger = logging.getLogger("StrategyExecutor")

class StrategyExecutor:
    """
    🤖 决策处理与智能体推理执行引擎 (StrategyExecutor)
    
    职责：
    1. 驱动单一探员进行 ReAct (Reason + Act) 思考循环。
    2. 解析大模型的 Function Calling 并安全路由至 ToolRegistry。
    3. 防御拦截：工具越权调用、API 异常熔断、思考死循环限制。
    4. 动态双语支持：根据探员的语言配置自动调整输出规范，解除纯中文硬性限制。
    """

    @staticmethod
    async def run_agent(
        agent: BaseAgent,
        symbol: str,
        features: Dict[str, Any],
        llm_client: BaseLLMProvider,
        session: aiohttp.ClientSession,
        tool_registry: ToolRegistry,
        token_tracker: Optional[Callable] = None
    ) -> Tuple[str, str, Optional[Dict[str, Any]]]:
        """
        核心执行流转管线。
        返回元组: (探员名称, 最终决策报告, 调度意图)
        """
        agent_name = agent.name
        agent_lang = getattr(agent, 'language', 'zh')
        
        # 1. 组装初始 System Prompt
        system_prompt = agent.get_system_prompt()
        
        # 🌟 动态双语指令：取消强制中文限制，根据探员语言配置注入灵活规范
        if agent_lang == 'en':
            lang_instr = (
                "\n\n[System Directive]\n"
                "1. Please use professional and rigorous English for your logical reasoning and final report.\n"
                "2. If external tools return results in other languages, please extract the key points and seamlessly integrate them into your English analysis."
            )
        else:
            lang_instr = (
                "\n\n【系统指令】\n"
                "1. 请使用专业、严密且地道的中文进行逻辑推理和撰写最终报告。\n"
                "2. 若外部工具（Tools）返回英文结果，请提炼核心要点并无缝融入你的中文分析中。"
            )
        
        system_prompt += lang_instr
        
        # 2. 获取该探员的特权工具列表与 Schema
        allowed_tools = getattr(agent, 'allowed_tools', [])
        all_schemas = tool_registry.get_all_tool_schemas() if tool_registry else []
        
        # 精准过滤出当前 AI 可见的 Tools Payload
        tools_payload = [schema for schema in all_schemas if schema["function"]["name"] in allowed_tools]
        
        # 3. 初始化上下文记忆栈
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"目标资产: {symbol}\n实时环境特征: {json.dumps(features, ensure_ascii=False)}"}
        ]
        
        # 4. 提取门面认证信息 (目前主要适配底层兼容 OpenAI 格式的调用)
        api_url = "https://api.deepseek.com/chat/completions" if "deepseek" in llm_client.model_name else ""
        
        headers = {
            "Authorization": f"Bearer {llm_client.api_key}",
            "Content-Type": "application/json"
        }

        max_turns = 6 # 🌟 防死循环：最大推理回合数
        
        for turn in range(max_turns):
            # 组装网络请求体
            payload = {
                "model": llm_client.model_name,
                "messages": messages,
                "temperature": agent.temperature
            }
            if tools_payload:
                payload["tools"] = tools_payload
                payload["tool_choice"] = "auto"
                
            try:
                # 🌟 核心修复：引入指数退避重连机制，防范 Connection reset by peer 和 ClientPayloadError
                request_success = False
                data = None
                
                for attempt in range(3):
                    try:
                        # 发射网络请求
                        async with session.post(api_url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                            if resp.status == 200:
                                # 💡 此时 payload 仍可能在传输中，使用 json() 会触发流式读取
                                data = await resp.json()
                                request_success = True
                                break
                            elif resp.status in [429, 500, 502, 503, 504]:
                                logger.warning(f"[{agent_name}] API 状态异常 ({resp.status})，触发退避重试 ({attempt+1}/3)...")
                                await asyncio.sleep(2 ** attempt)
                                continue
                            else:
                                error_text = await resp.text()
                                logger.error(f"[{agent_name}] API 请求失败 {resp.status}: {error_text}")
                                err_ret = f"Interface Error {resp.status}" if agent_lang == "en" else f"接口响应异常 {resp.status}"
                                return agent_name, err_ret, None
                    except (aiohttp.ClientPayloadError, aiohttp.ClientConnectionError, asyncio.TimeoutError) as e:
                        logger.warning(f"[{agent_name}] 网络底座断裂 ({type(e).__name__})，触发退避重试 ({attempt+1}/3)...")
                        await asyncio.sleep(2 ** attempt)
                        continue
                        
                if not request_success or data is None:
                    logger.error(f"🛑 [{agent_name}] 连续 3 次网络请求失败，强制熔断本轮推理。")
                    err_msg = "Network Timeout or Connection Reset" if agent_lang == "en" else "网络持续超时或连接被重置"
                    return agent_name, err_msg, None
                    
                # 🌟 审计 Token 消耗
                usage = data.get("usage", {})
                p_tokens = usage.get("prompt_tokens", 0)
                c_tokens = usage.get("completion_tokens", 0)
                if token_tracker:
                    token_tracker(p_tokens, c_tokens, llm_client.model_name)
                    
                message = data["choices"][0]["message"]
                messages.append(message) # 记录 AI 的回复入栈
                
                # 🌟 检查是否触发了工具调用 (Function Calling)
                tool_calls = message.get("tool_calls")
                if not tool_calls:
                    # 🔴 退出条件：没有工具调用，说明大模型已经得出最终结论
                    final_report = message.get("content", "").strip()
                    intent = agent.parse_intent(final_report, features) if hasattr(agent, 'parse_intent') else None
                    return agent_name, final_report, intent
                    
                # 🟢 ReAct Loop: 解析并物理执行工具
                for tool_call in tool_calls:
                    tool_name = tool_call["function"]["name"]
                    tool_id = tool_call["id"]
                    
                    try:
                        tool_args = json.loads(tool_call["function"]["arguments"])
                    except json.JSONDecodeError:
                        tool_args = {}
                        
                    # 🛡️ 物理防线：越权调用拦截
                    if tool_name not in allowed_tools:
                        logger.warning(f"🛡️ [{agent_name}] 企图越权调用 {tool_name}，已被系统拦截！")
                        deny_msg = (
                            f"Permission Denied: You do not have permission to use the tool '{tool_name}'."
                            if agent_lang == "en" else
                            f"权限拒绝：你未被授权使用工具 '{tool_name}'。"
                        )
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_id,
                            "name": tool_name,
                            "content": deny_msg
                        })
                        continue
                        
                    # 🛠️ 授权通过，深入底层注册中心执行武器库逻辑
                    logger.info(f"🛠️ [{agent_name}] 正在调用兵器谱: {tool_name} {tool_args}")
                    tool_result = await tool_registry.execute_tool(tool_name, tool_args)
                    
                    # 📝 将执行结果投喂给大模型上下文
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_id,
                        "name": tool_name,
                        "content": str(tool_result)
                    })
                        
            except Exception as e:
                logger.error(f"[{agent_name}] 推理循环异常: {e}", exc_info=True)
                err_msg = f"Internal Error: {str(e)}" if agent_lang == "en" else f"内部异常: {str(e)}"
                return agent_name, err_msg, None
                
        # 🛑 防护网触发：如果达到 6 个回合还没出结果，强行熔断
        logger.error(f"🛑 [{agent_name}] 推理回合数超限 ({max_turns} 次)，强制终止循环防范账单爆雷。")
        err_msg = "Error: Inference turn limit reached (Overload)" if agent_lang == "en" else "错误: 推理回合达到上限 (思考过载)"
        return agent_name, err_msg, None