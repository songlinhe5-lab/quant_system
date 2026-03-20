import logging
import json
import aiohttp
from typing import Optional, Dict, Any, Callable

from src.core.llm.base_provider import BaseLLMProvider

logger = logging.getLogger("GeminiProvider")

class GeminiProvider(BaseLLMProvider):
    """
    🚀 Gemini 大模型门面实现
    专精于适配 Google Gemini 接口标准 (Google AI Studio)。
    """
    async def generate(self, session: aiohttp.ClientSession, system_prompt: str, user_prompt: str, token_callback: Callable) -> Optional[Dict[str, Any]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json"
            }
        }

        try:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    
                    # Token 消耗审计
                    usage = data.get("usageMetadata", {})
                    if token_callback:
                        token_callback("RAG_Gemini", self.model_name, usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0))
                    
                    candidates = data.get("candidates", [])
                    if candidates:
                        content = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                        content = content.replace("```json", "").replace("```", "").strip()
                        return json.loads(content)
                    return None
                else:
                    err = await resp.text()
                    logger.error(f"Gemini API 调用失败: {resp.status} - {err}")
                    return None
        except Exception as e:
            logger.error(f"Gemini 生成异常: {e}")
            return None