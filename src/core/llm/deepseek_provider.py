import logging
import json
import aiohttp
from typing import Optional, Dict, Any, Callable

from src.core.llm.base_provider import BaseLLMProvider

logger = logging.getLogger("DeepSeekProvider")

class DeepSeekProvider(BaseLLMProvider):
    """
    🐋 DeepSeek 大模型门面实现
    专精于适配 DeepSeek-Chat/Coder 接口标准与返回结构。
    """
    async def generate(self, session: aiohttp.ClientSession, system_prompt: str, user_prompt: str, token_callback: Callable) -> Optional[Dict[str, Any]]:
        url = "https://api.deepseek.com/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt}, 
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"}
        }

        try:
            async with session.post(url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    
                    # Token 消耗审计
                    usage = data.get("usage", {})
                    if token_callback:
                        token_callback("RAG_DeepSeek", self.model_name, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
                    
                    content = data["choices"][0]["message"]["content"].strip()
                    content = content.replace("```json", "").replace("```", "").strip()
                    return json.loads(content)
                else:
                    err = await resp.text()
                    logger.error(f"DeepSeek API 调用失败: {resp.status} - {err}")
                    return None
        except Exception as e:
            logger.error(f"DeepSeek 生成异常: {e}")
            return None