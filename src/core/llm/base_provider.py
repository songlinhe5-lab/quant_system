import aiohttp
from typing import Optional, Dict, Any, Callable
from abc import ABC, abstractmethod

class BaseLLMProvider(ABC):
    """
    🧠 大模型服务提供商基类 (Base LLM Provider)
    定义统一的生成标准，所有接入系统的 LLM 必须实现此接口。
    """
    def __init__(self, api_key: str, model_name: str):
        self.api_key = api_key
        self.model_name = model_name

    @abstractmethod
    async def generate(self, session: aiohttp.ClientSession, system_prompt: str, user_prompt: str, token_callback: Callable) -> Optional[Dict[str, Any]]:
        """
        统一生成接口
        :param session: 复用的 aiohttp 会话池
        :param system_prompt: 系统级指令
        :param user_prompt: 用户级指令
        :param token_callback: Token 消耗审计的回调函数
        :return: 解析后的 JSON 字典，若失败则返回 None
        """
        pass