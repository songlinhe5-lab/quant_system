import logging
import json
import os
import asyncio
import aiohttp
import time
from typing import List, Dict, Any, Optional
import random

from src.core.event_bus import EventBus
from src.core.context import SystemContext
# 这里完美对齐了你原汁原味的底层契约
from src.core.models import TickEvent, SignalEvent, ActionType, StockEntity

logger = logging.getLogger("ai_agent_strategy")

class AIAgentStrategy:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        params = self.context.config.get("strategy_params", {})
        self.watch_list: List[str] = params.get("watch_list", [])
        
        # 🟢 保持为 15
        self.window_size = 15 
        
        self.market_data: Dict[str, List[StockEntity]] = {sym: [] for sym in self.watch_list}
        
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.api_url = "https://api.deepseek.com/chat/completions"
        self.model_name = "deepseek-chat"
        self.session: Optional[aiohttp.ClientSession] = None

    async def startup(self) -> None:
        if not self.api_key:
            logger.warning("⚠️ 未配置 DEEPSEEK_API_KEY，AI 大脑调用可能会失败！")
        self.session = aiohttp.ClientSession()
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info(f"🤖 AI 量化大脑已唤醒 (防腐层增强版) | 模型: {self.model_name}")

    async def shutdown(self) -> None:
        if self.session and not self.session.closed:
            await self.session.close()
        logger.info("🤖 AI 量化大脑已安全进入休眠。")

    def _calculate_features(self, ticks: List[StockEntity]) -> Dict[str, Any]:
        prices = [float(t.price) for t in ticks]
        volumes = [int(t.volume or 0) for t in ticks] # 优雅防御 None
        
        current_price = prices[-1]
        current_volume = volumes[-1]
        
        # 模拟 1% 到 3% 的价格波动
        current_price = current_price * random.uniform(0.97, 1.03)
        
        sma = sum(prices) / len(prices)
        interval_return = (prices[-1] - prices[0]) / prices[0] if prices[0] > 0 else 0
        avg_volume = sum(volumes) / len(volumes)
        volume_spike = current_volume / (avg_volume + 1e-5)
        
        return {
            "window_size": len(ticks),
            "current_price": round(current_price, 2),
            "sma": round(sma, 2),
            "price_to_sma_ratio": round(current_price / sma, 4) if sma > 0 else 1.0,
            "interval_return_pct": round(interval_return * 100, 4),
            "current_volume": current_volume,
            "average_volume": int(avg_volume),
            "volume_spike_ratio": round(volume_spike, 2),
            "price_sequence": [round(p, 2) for p in prices],
        }

    async def _call_llm(self, symbol: str, features: Dict[str, Any]) -> Dict[str, Any]:
        if self.session is None:
            return {"action": "HOLD", "reason": "Session error", "confidence": 0}

        system_prompt = "你是一个冷酷的量化AI。如果数据异常请输出HOLD。必须输出合法JSON: {\"action\": \"BUY\"|\"SELL\"|\"HOLD\", \"reason\": \"...\", \"confidence\": 0-100}"
        user_prompt = f"当前标的: {symbol}\n多维特征: {json.dumps(features)}"

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model_name,
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            "temperature": 0.1,
            "response_format": {"type": "json_object"}
        }

        try:
            async with self.session.post(self.api_url, headers=headers, json=payload, timeout=15) as response:
                if response.status == 401:
                    logger.error("❌ [API 鉴权失败] 你的 DEEPSEEK_API_KEY 无效或已过期！请检查 .env 文件。")
                    # 可选：触发系统熔断，停止无谓的请求
                    # self.context.halt() 
                    return {"action": "HOLD", "reason": "Auth Failed", "confidence": 0}
                elif response.status != 200:
                    return {"action": "HOLD", "reason": f"API Error {response.status}", "confidence": 0}
                result = await response.json()
                return json.loads(result["choices"][0]["message"]["content"])
        except Exception as e:
            return {"action": "HOLD", "reason": str(e), "confidence": 0}

    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if symbol not in self.watch_list:
            return
            
        self.market_data[symbol].append(event.entity)
        
        # 🟢 打印进度条
        logger.info(f"⏳ [{symbol}] 数据收集进度: {len(self.market_data[symbol])}/{self.window_size}")
        
        if len(self.market_data[symbol]) >= self.window_size:
            latest = self.market_data[symbol][-1]
            
            # 🚨 防腐层拦截
            if latest.price <= 0 or latest.volume is None or latest.volume <= 0:
                logger.error(
                    f"❌ [防腐层拦截] 发现 {symbol} 数据异常！(价:{latest.price}, 量:{latest.volume}) 强制中断 AI 决策！"
                )
                self.market_data[symbol].pop(0)
                return

            logger.info(f"🤔 [AI 思考中] 正在深度推理 {symbol} ...")
            features = self._calculate_features(self.market_data[symbol])
            decision = await self._call_llm(symbol, features)
            
            action_str = decision.get("action", "HOLD").upper()
            reason = decision.get("reason", "No reason provided")
            confidence = float(decision.get("confidence", 50))
            
            logger.info(f"💡 [AI 决策] {symbol}: {action_str} | 置信度: {confidence}% | 理由: {reason}")
            
            if action_str in ["BUY", "SELL"]:
                action_enum = ActionType.BUY if action_str == "BUY" else ActionType.SELL
                event_id = f"SIG_{symbol}_{int(time.time())}"
                rationale_str = json.dumps({"reason": reason, "features": features}, ensure_ascii=False)
                
                sig = SignalEvent(
                    event_id=event_id,
                    source_plugin="AIAgentStrategy",
                    symbol=symbol,
                    action=action_enum,
                    suggested_quantity=100,
                    confidence_score=confidence,
                    rationale=rationale_str
                )
                self.event_bus.publish(sig)
            
            self.market_data[symbol].pop(0)