import json
import logging
import inspect
from abc import ABC, abstractmethod
import time
from typing import Dict, Any, List, Optional

logger = logging.getLogger("AgenticTools")

class BaseTool(ABC):
    """
    AI 原子工具基类 (The Base Weapon)
    所有供大模型调用的外部工具必须继承此基类。
    """
    
    @property
    @abstractmethod
    def name(self) -> str:
        """工具的唯一标识符 (例如: 'search_web')，需符合大模型函数命名规范"""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """
        工具的详细描述。
        ⚠️ 极其重要：大模型完全依赖这段描述来决定何时调用此工具！
        """
        pass

    @property
    @abstractmethod
    def parameters_schema(self) -> Dict[str, Any]:
        """
        返回严格符合 JSON Schema 规范的参数定义。
        例如:
        {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "搜索关键词"}},
            "required": ["query"]
        }
        """
        pass

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """
        工具的真实物理执行逻辑。
        由 ToolRegistry 捕获大模型的意图后，注入 kwargs 并触发。
        """
        pass

    def to_openai_format(self) -> Dict[str, Any]:
        """将工具转换为 OpenAI / DeepSeek API 所需的 tools 数组格式"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema
            }
        }

class ToolRegistry:
    """
    工具注册中心 (The Armory)
    管理并路由大模型所有的工具调用请求。
    """
    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool):
        if tool.name in self._tools:
            logger.warning(f"⚠️ 工具 {tool.name} 已存在，将被覆盖。")
        self._tools[tool.name] = tool
        logger.debug(f"🛠️ [工具库] 武器已装载: {tool.name}")

    def get_all_tool_schemas(self) -> List[Dict[str, Any]]:
        """获取所有已注册武器的说明书，用于塞入 LLM 的请求体中"""
        return [tool.to_openai_format() for tool in self._tools.values()]

    async def execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """
        接收大模型的执行指令，路由到具体的物理工具并返回结果。
        现在由 @async_ttl_cache 装饰器负责缓存。
        """
        tool = self._tools.get(tool_name)
        if not tool:
            error_msg = f"❌ [Tool Error] 未找到名为 '{tool_name}' 的工具。"
            logger.error(error_msg)
            return json.dumps({"error": error_msg}, ensure_ascii=False)
            
        try:
            logger.info(f"⚙️ [Tool Execution] 探员正在使用武器: {tool_name} | 参数: {arguments}")
            result = await tool.execute(**arguments)
            
            # 确保结果可被序列化
            if isinstance(result, (dict, list, int, float, str, bool, type(None))):
                return json.dumps(result, ensure_ascii=False)
            else:
                return str(result)
            
        except Exception as e:
            error_msg = f"❌ [Tool Error] {tool_name} 执行崩溃: {e}"
            logger.error(error_msg, exc_info=True)
            return json.dumps({"error": str(e)}, ensure_ascii=False)