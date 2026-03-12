import json
import logging
import aiohttp
from abc import ABC, abstractmethod
from typing import Dict, Any, Tuple

logger = logging.getLogger("Agents")

class BaseAgent(ABC):
    """
    赛博华尔街：智能体基类 (The DNA of all Agents)
    """
    def __init__(self, name: str, weight: float, temperature: float, veto_power: bool = False):
        self.name = name
        self.weight = weight
        self.temperature = temperature
        self.veto_power = veto_power

    @abstractmethod
    def should_wake_up(self, symbol: str, features: Dict[str, Any]) -> bool:
        """
        幕僚长判定函数：根据当前特征，该 Agent 是否需要被唤醒参会？
        (必须是纯同步的高速判定逻辑，返回 True 唤醒)
        """
        pass

    @abstractmethod
    def get_system_prompt(self) -> str:
        """
        返回该 Agent 的专属人设与分析指令
        """
        pass

    async def analyze(self, symbol: str, features: Dict[str, Any], api_url: str, api_key: str, model_name: str, session: aiohttp.ClientSession) -> Tuple[str, str]:
        """
        执行推理，返回 (Agent名字, 分析报告)
        """
        system_prompt = self.get_system_prompt()
        user_prompt = f"Target Asset: {symbol}\nMarket Features: {json.dumps(features, indent=2)}"
        
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": self.temperature, # 注入专属情感度
        }

        try:
            async with session.post(api_url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    report = data["choices"][0]["message"]["content"].strip()
                    logger.debug(f"🗣️ [{self.name}] 发言完毕。")
                    return self.name, report
                else:
                    err_msg = await resp.text()
                    return self.name, f"Error: HTTP {resp.status} - {err_msg}"
        except Exception as e:
            return self.name, f"Network Error: {str(e)}"