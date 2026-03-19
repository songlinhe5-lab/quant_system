import unittest
from unittest.mock import MagicMock, patch, AsyncMock
import json
import asyncio
import time
from typing import Dict, Any

# 假设您的代码在 src.core.agentic_tools 中，请根据实际路径调整
from src.core.agentic_tools import BaseTool, ToolRegistry

# ==========================================
# 🛠️ 具体的测试工具实现 (Concrete Tool for Testing)
# ==========================================
class MockWeatherTool(BaseTool):
    """一个模拟的天气查询工具，用于测试框架逻辑"""
    @property
    def name(self) -> str: return "get_weather"

    @property
    def description(self) -> str: return "获取指定城市的天气状况"

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "城市名称"}
            },
            "required": ["city"]
        }

    async def execute(self, **kwargs) -> Any:
        city = kwargs.get("city", "Unknown")
        if city == "ErrorCity":
            raise Exception("API Connection Timeout")
        if city == "EmptyCity":
            return {}
        return {"city": city, "temp": 25, "unit": "Celsius"}


class TestAgenticTools(unittest.IsolatedAsyncioTestCase):
    """
    🧪 AI 原子工具与注册中心核心单元测试
    覆盖：工具注册、OpenAI 格式转换、多级缓存机制、异常与空值兜底。
    """

    async def asyncSetUp(self):
        self.registry = ToolRegistry()
        self.weather_tool = MockWeatherTool()
        self.registry.register(self.weather_tool)

    # ==========================================
    # 1. 基础注册与 Schema 测试
    # ==========================================
    def test_tool_registration(self):
        """测试工具是否正确装载至注册中心"""
        self.assertIn("get_weather", self.registry._tools)
        schemas = self.registry.get_all_tool_schemas()
        self.assertEqual(len(schemas), 1)
        self.assertEqual(schemas[0]["function"]["name"], "get_weather")

    def test_openai_format_compliance(self):
        """测试 Schema 转换是否符合 OpenAI/DeepSeek 标准"""
        fmt = self.weather_tool.to_openai_format()
        self.assertEqual(fmt["type"], "function")
        self.assertEqual(fmt["function"]["name"], "get_weather")
        self.assertIn("parameters", fmt["function"])
        self.assertIn("required", fmt["function"]["parameters"])

    # ==========================================
    # 2. 核心执行与缓存防线 1 (TTL 缓存)
    # ==========================================
    async def test_execute_and_cache_hit(self):
        """测试防线 1：在 TTL 期限内重复调用应击中缓存"""
        args = {"city": "Shanghai"}
        
        with patch.object(MockWeatherTool, 'execute', side_effect=self.weather_tool.execute) as mock_exec:
            # 第一次调用：真实执行
            res1 = await self.registry.execute_tool("get_weather", args)
            self.assertIn("Shanghai", res1)
            self.assertEqual(mock_exec.call_count, 1)

            # 第二次调用：应当击中缓存 (默认 300s 内)
            res2 = await self.registry.execute_tool("get_weather", args)
            self.assertEqual(res1, res2)
            self.assertEqual(mock_exec.call_count, 1) # 计数不应增加

    # ==========================================
    # 3. 缓存防线 2 (空结果兜底)
    # ==========================================
    async def test_empty_result_fallback(self):
        """测试防线 2：当 API 返回空值时，尝试提取过期老缓存续命"""
        args = {"city": "EmptyCity"}
        cache_key = self.registry._generate_cache_key("get_weather", args)
        
        # 1. 人为注入一条 1 小时前的老缓存 (超过 300s 但在 86400s 内)
        old_data = json.dumps({"city": "EmptyCity", "status": "Previously OK"})
        self.registry._tool_cache[cache_key] = {"data": old_data, "ts": time.time() - 3600}

        # 2. 执行工具，该工具会对 "EmptyCity" 返回 {} (空字典)
        result = await self.registry.execute_tool("get_weather", args)
        
        # 🌟 断言：系统应检测到空值，并强行返回了老缓存而不是空结果
        self.assertEqual(result, old_data)
        self.assertIn("Previously OK", result)

    # ==========================================
    # 4. 缓存防线 3 (崩溃兜底)
    # ==========================================
    async def test_crash_fallback_with_old_cache(self):
        """测试防线 3：工具执行崩溃时，尝试使用历史缓存兜底"""
        args = {"city": "ErrorCity"}
        cache_key = self.registry._generate_cache_key("get_weather", args)
        
        # 1. 准备历史缓存
        old_data = json.dumps({"city": "ErrorCity", "temp": 20})
        self.registry._tool_cache[cache_key] = {"data": old_data, "ts": time.time() - 7200} # 2小时前

        # 2. 执行触发崩溃的城市
        result = await self.registry.execute_tool("get_weather", args)
        
        # 🌟 断言：虽然发生了 Exception，但由于有历史缓存，AI 仍能拿到数据
        self.assertEqual(result, old_data)

    async def test_crash_no_fallback_if_too_old(self):
        """测试场景：缓存过于久远 (超过 24小时)，拒绝兜底并抛错"""
        args = {"city": "ErrorCity"}
        cache_key = self.registry._generate_cache_key("get_weather", args)
        
        # 1. 注入 25 小时前的缓存 (超过 86400s)
        self.registry._tool_cache[cache_key] = {
            "data": "old", "ts": time.time() - 90000 
        }

        # 2. 执行
        result = await self.registry.execute_tool("get_weather", args)
        
        # 🌟 断言：缓存失效，返回 JSON 格式的错误信息
        res_json = json.loads(result)
        self.assertIn("error", res_json)
        self.assertIn("API Connection Timeout", res_json["error"])

    # ==========================================
    # 5. 异常边界测试
    # ==========================================
    async def test_tool_not_found(self):
        """测试场景：调用不存在的工具名"""
        result = await self.registry.execute_tool("magic_teleport", {"to": "Mars"})
        self.assertIn("未找到名为 'magic_teleport' 的工具", result)

    async def test_cache_key_stability(self):
        """验证参数顺序不同但内容相同时，Key 是否一致 (Hash 稳定性)"""
        args1 = {"a": 1, "b": 2}
        args2 = {"b": 2, "a": 1}
        key1 = self.registry._generate_cache_key("test", args1)
        key2 = self.registry._generate_cache_key("test", args2)
        self.assertEqual(key1, key2)

if __name__ == '__main__':
    unittest.main()