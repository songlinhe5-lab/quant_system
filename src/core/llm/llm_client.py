import logging
from typing import Optional

# 🌟 引入基类用于类型注解
from src.core.llm.base_provider import BaseLLMProvider

logger = logging.getLogger("LLMClientRouter")

class LLMClientRouter:
    """
    🧠 大模型路由管家 (LLM Client Router)
    职责：
    将模型实例的获取与降级逻辑从具体业务组件中抽离，统一管理大模型实例的寻址。
    支持未来扩展出更多的负载均衡或 Token 熔断路由策略。
    """
    def __init__(self, context):
        self.context = context

    def get_provider_by_type(self, provider_type: str) -> Optional[BaseLLMProvider]:
        """
        🎯 能力 1：按类型精确获取大模型实例
        """
        llm_clients = getattr(self.context, 'llm_clients', {})
        if provider_type in llm_clients:
            return llm_clients[provider_type]
            
        # 兼容旧版单例直接挂载模式 (兜底)
        single_client = getattr(self.context, 'llm_client', None)
        if single_client:
            return single_client
            
        return None

    def get_preferred_provider(self, preferred_provider: str) -> Optional[BaseLLMProvider]:
        """
        🎯 能力 2：获取配置的首选大模型实例
        """
        return self.get_provider_by_type(preferred_provider)