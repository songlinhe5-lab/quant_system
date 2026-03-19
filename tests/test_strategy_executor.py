from typing import Any, Dict
import unittest
from unittest.mock import MagicMock, AsyncMock
import asyncio
import json

from aiohttp import ClientSession

# 假设 StrategyExecutor 存在于 src.core.executors.strategy_executor，请根据实际路径调整
from src.plugins.strategies.agents.base_agent import BaseAgent
from src.plugins.strategies.strategy_executor import StrategyExecutor

class DummyAgent(BaseAgent):
    """伪造一个轻量级的探员用于测试"""
    def __init__(self):
        self.name = "Test_Agent"
        self.temperature = 0.1
        self.allowed_tools = ["mock_weather_tool"]
        
    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        return True

    def get_system_prompt(self):
        return "You are a helpful assistant."

    def parse_intent(self, report, features):
        return {"parsed_status": "success"}


class AsyncMockResponse:
    """辅助类：伪造 aiohttp 异步响应"""
    def __init__(self, status=200, json_data=None, text_data=""):
        self.status = status
        self._json_data = json_data or {}
        self._text_data = text_data

    async def json(self):
        return self._json_data

    async def text(self):
        return self._text_data


class MockAiohttpSession(ClientSession):
    """辅助类：伪造 aiohttp.ClientSession 支持多轮顺序返回"""
    def __init__(self, responses):
        self.responses = responses
        self.call_count = 0
        self.post_kwargs_history = []

    def post(self, url, **kwargs):
        self.post_kwargs_history.append(kwargs)
        resp = self.responses[self.call_count]
        self.call_count += 1
        
        class AsyncContextManager:
            async def __aenter__(self):
                return resp
            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass
        return AsyncContextManager()


class TestStrategyExecutor(unittest.IsolatedAsyncioTestCase):
    """
    🤖 决策处理与智能体推理执行引擎 (StrategyExecutor) 单元测试
    """

    def setUp(self):
        self.agent = DummyAgent()
        self.symbol = "US.AAPL"
        self.features = {"RSI": 30}
        self.api_url = "https://api.mock.com/chat"
        self.api_key = "test_key"
        self.model_name = "test-model-chat"
        
        # 伪造 ToolRegistry
        self.tool_registry = MagicMock()
        self.tool_registry.get_all_tool_schemas.return_value = [
            {"function": {"name": "mock_weather_tool", "description": "Get weather"}},
            {"function": {"name": "unauthorized_tool", "description": "Secret tool"}}
        ]
        self.tool_registry.execute_tool = AsyncMock(return_value="Sunny, 25°C")
        
        # 伪造 Token 追踪器
        self.token_tracker = MagicMock()

    async def test_direct_response_success(self):
        """测试场景 1：大模型直接返回最终报告，无需工具调用"""
        mock_response = AsyncMockResponse(
            status=200,
            json_data={
                "choices": [{"message": {"content": "今天非常适合买入 AAPL。"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50}
            }
        )
        session = MockAiohttpSession([mock_response])

        agent_name, report, intent = await StrategyExecutor.run_agent(
            agent=self.agent, symbol=self.symbol, features=self.features,
            api_url=self.api_url, api_key=self.api_key, model_name=self.model_name,
            session=session, tool_registry=self.tool_registry, token_tracker=self.token_tracker
        )

        # 验证返回结果
        self.assertEqual(agent_name, "Test_Agent")
        self.assertEqual(report, "今天非常适合买入 AAPL。")
        self.assertEqual(intent, {"parsed_status": "success"})
        
        # 验证强制中文指令是否被注入
        first_call_kwargs = session.post_kwargs_history[0]
        sys_prompt = first_call_kwargs["json"]["messages"][0]["content"]
        self.assertIn("【绝对指令】", sys_prompt)
        self.assertIn("禁止输出任何英文报告内容", sys_prompt)
        
        # 验证 Token 追踪器被正确调用
        self.token_tracker.assert_called_once_with(100, 50, "test-model-chat")

    async def test_react_loop_with_tool_call(self):
        """测试场景 2：大模型触发工具调用 (ReAct 多轮循环)"""
        # 第一轮：AI 请求调用天气工具
        resp_turn_1 = AsyncMockResponse(
            status=200,
            json_data={
                "choices": [{"message": {
                    "tool_calls": [{
                        "id": "call_123",
                        "function": {"name": "mock_weather_tool", "arguments": '{"location": "NY"}'}
                    }]
                }}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}
            }
        )
        # 第二轮：AI 根据工具返回结果生成最终报告
        resp_turn_2 = AsyncMockResponse(
            status=200,
            json_data={
                "choices": [{"message": {"content": "纽约天气晴朗，建议买入。"}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 20}
            }
        )
        session = MockAiohttpSession([resp_turn_1, resp_turn_2])

        agent_name, report, intent = await StrategyExecutor.run_agent(
            agent=self.agent, symbol=self.symbol, features=self.features,
            api_url=self.api_url, api_key=self.api_key, model_name=self.model_name,
            session=session, tool_registry=self.tool_registry, token_tracker=self.token_tracker
        )

        # 验证大模型进行了两轮对话
        self.assertEqual(session.call_count, 2)
        # 验证工具被物理执行
        self.tool_registry.execute_tool.assert_called_once_with("mock_weather_tool", {"location": "NY"})
        # 验证最终输出
        self.assertEqual(report, "纽约天气晴朗，建议买入。")
        self.assertEqual(self.token_tracker.call_count, 2)

    async def test_unauthorized_tool_defense(self):
        """测试场景 3：物理防御验证 - 阻止 AI 幻觉调用越权工具"""
        resp_turn_1 = AsyncMockResponse(
            status=200,
            json_data={
                "choices": [{"message": {
                    "tool_calls": [{
                        "id": "call_bad",
                        "function": {"name": "unauthorized_tool", "arguments": '{}'}
                    }]
                }}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}
            }
        )
        resp_turn_2 = AsyncMockResponse(
            status=200,
            json_data={
                "choices": [{"message": {"content": "抱歉，我没有权限使用该工具。"}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 20}
            }
        )
        session = MockAiohttpSession([resp_turn_1, resp_turn_2])

        await StrategyExecutor.run_agent(
            agent=self.agent, symbol=self.symbol, features=self.features,
            api_url=self.api_url, api_key=self.api_key, model_name=self.model_name,
            session=session, tool_registry=self.tool_registry
        )

        # 验证越权工具没有被物理执行
        self.tool_registry.execute_tool.assert_not_called()
        
        # 验证第二轮请求中是否正确向大模型反馈了越权拦截信息
        second_call_kwargs = session.post_kwargs_history[1]
        last_injected_message = second_call_kwargs["json"]["messages"][-1]["content"]
        self.assertIn("Permission Denied", last_injected_message)
        self.assertIn("unauthorized_tool", last_injected_message)

    async def test_http_api_error_handling(self):
        """测试场景 4：大模型 API 返回非 200 状态码时的容灾降级"""
        mock_response = AsyncMockResponse(status=502, text_data="Bad Gateway")
        session = MockAiohttpSession([mock_response])

        agent_name, report, intent = await StrategyExecutor.run_agent(
            agent=self.agent, symbol=self.symbol, features=self.features,
            api_url=self.api_url, api_key=self.api_key, model_name=self.model_name,
            session=session, tool_registry=self.tool_registry
        )

        self.assertEqual(agent_name, "Test_Agent")
        self.assertIn("接口响应异常 502", report)
        self.assertIsNone(intent)

    async def test_max_turns_overload_protection(self):
        """测试场景 5：防范大模型陷入无限调用工具的死循环 (超过 max_turns=6)"""
        # 制造一个一直要求调用工具的无限响应流
        infinite_responses = [
            AsyncMockResponse(
                status=200,
                json_data={
                    "choices": [{"message": {
                        "tool_calls": [{"id": f"call_{i}", "function": {"name": "mock_weather_tool", "arguments": "{}"}}]
                    }}]
                }
            ) for i in range(7) # 提供大于 6 次的响应
        ]
        session = MockAiohttpSession(infinite_responses)

        agent_name, report, intent = await StrategyExecutor.run_agent(
            agent=self.agent, symbol=self.symbol, features=self.features,
            api_url=self.api_url, api_key=self.api_key, model_name=self.model_name,
            session=session, tool_registry=self.tool_registry
        )

        # 验证引擎在循环 6 次后强行斩断了执行链
        self.assertEqual(session.call_count, 6)
        self.assertEqual(report, "错误: 推理回合达到上限 (思考过载)")
        self.assertIsNone(intent)

if __name__ == '__main__':
    unittest.main()