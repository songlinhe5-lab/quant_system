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
        # 🌟 新增：全局工具缓存池 { "tool_name_args_hash": {"data": result, "ts": 12345678} }
        self._tool_cache: Dict[str, Dict[str, Any]] = {}
        self.cache_ttl_seconds = 300 # 默认缓存 5 分钟，防同一时刻多个探员重复调用或 API 崩溃
        self.max_fallback_ttl_seconds = 86400 # 🌟 新增：最大兜底容忍时间 (24小时)，太老的数据宁可报错也不喂给大模型

    def register(self, tool: BaseTool):
        if tool.name in self._tools:
            logger.warning(f"⚠️ 工具 {tool.name} 已存在，将被覆盖。")
        self._tools[tool.name] = tool
        logger.debug(f"🛠️ [工具库] 武器已装载: {tool.name}")

    def get_all_tool_schemas(self) -> List[Dict[str, Any]]:
        """获取所有已注册武器的说明书，用于塞入 LLM 的请求体中"""
        return [tool.to_openai_format() for tool in self._tools.values()]
    
    def _generate_cache_key(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        # 对参数进行稳定排序后做 Hash，确保相同的参数生成相同的 Key
        args_str = json.dumps(arguments, sort_keys=True)
        return f"{tool_name}_{args_str}"

    async def execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """
        接收大模型的执行指令，路由到具体的物理工具并返回结果。
        """
        tool = self._tools.get(tool_name)
        if not tool:
            error_msg = f"❌ [Tool Error] 未找到名为 '{tool_name}' 的工具。"
            logger.error(error_msg)
            return error_msg
        
        cache_key = self._generate_cache_key(tool_name, arguments)
        current_ts = time.time()
        
        # 🌟 防线 1：如果在 5 分钟内刚调用过一模一样的参数，直接返回缓存！(极大节约 API 与 Token)
        if cache_key in self._tool_cache:
            cached_item = self._tool_cache[cache_key]
            if current_ts - cached_item["ts"] < self.cache_ttl_seconds:
                logger.debug(f"⚡ [Tool Cache] 武器 {tool_name} 击中缓存，瞬间返回。")
                return cached_item["data"]
            
        try:
            logger.info(f"⚙️ [Tool Execution] 探员正在使用武器: {tool_name} | 参数: {arguments}")
            # 框架占位：执行具体逻辑
            result = await tool.execute(**arguments)
            
            # 🌟 验证返回值是否为空数据 (防止 API 抽风返回 [] 或 {})
            is_empty_result = False
            if result is None: is_empty_result = True
            elif isinstance(result, (dict, list)) and len(result) == 0: is_empty_result = True
            elif isinstance(result, str) and result.strip() == "": is_empty_result = True
            
            if is_empty_result:
                # 🌟 防线 2：API 返回了空数据，尝试提取过期老缓存续命，防止大模型恐慌 VETO！
                if cache_key in self._tool_cache:
                    if current_ts - cached_item["ts"] < self.max_fallback_ttl_seconds:
                        logger.warning(f"⚠️ [Tool API 异常] 武器 {tool_name} 返回空数据，强行使用过期历史缓存兜底防恐慌！")
                        return cached_item["data"]
                    else:
                        logger.error(f"❌ [Tool 异常] 武器 {tool_name} 返回空数据，且历史缓存已超过 {self.max_fallback_ttl_seconds} 秒，拒绝兜底！")
                    
                res_str = json.dumps({"error": "Data currently unavailable or API limits reached."}, ensure_ascii=False)
                return res_str

            # 正常执行成功，更新缓存
            res_str = json.dumps(result, ensure_ascii=False)
            self._tool_cache[cache_key] = {"data": res_str, "ts": current_ts}
            return res_str
            
        except Exception as e:
            # 🌟 防线 3：发生网络/代码崩溃，尝试老缓存续命
            if cache_key in self._tool_cache:
                cached_item = self._tool_cache[cache_key]
                if current_ts - cached_item["ts"] < self.max_fallback_ttl_seconds:
                    logger.warning(f"⚠️ [Tool 崩溃] {tool_name} 执行失败 ({e})，使用历史缓存兜底！")
                    return cached_item["data"]
                else:
                    logger.error(f"❌ [Tool 崩溃] 武器 {tool_name} 崩溃，且缓存过于久远，放弃兜底。")
                
            error_msg = f"❌ [Tool Error] {tool_name} 执行崩溃: {e}"
            logger.error(error_msg, exc_info=True)
            return json.dumps({"error": str(e)}, ensure_ascii=False)