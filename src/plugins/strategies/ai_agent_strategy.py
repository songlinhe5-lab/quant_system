import logging
import json
import asyncio
import aiohttp
import os
from collections import deque
from typing import Dict, Optional
from datetime import datetime

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import TickEvent, SignalEvent, ActionType, StockEntity

logger = logging.getLogger("ai_agent_strategy")

class AIAgentStrategy:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        # 观察窗口延长至 15 个 Tick，提供更充分的技术指标计算空间
        self.window_size = 15
        # 优化：现在我们存储整个 StockEntity 对象，而不仅仅是价格
        self.history: Dict[str, deque] = {}
        
        self.is_thinking: Dict[str, bool] = {} 
        self.is_holding: Dict[str, bool] = {}  
        
        self.api_key = os.getenv("OPENAI_API_KEY", "your_api_key")
        self.api_url = os.getenv("LLM_API_URL", "https://api.openai.com/v1/chat/completions")
        self.model_name = os.getenv("LLM_MODEL", "gpt-3.5-turbo")
        self.session: Optional[aiohttp.ClientSession] = None

    async def startup(self) -> None:
        self.session = aiohttp.ClientSession()
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info(f"🤖 AI 量化大脑已唤醒 (特征工程增强版) | 模型接入点: {self.model_name}")

    async def shutdown(self) -> None:
        if self.session:
            await self.session.close()
        logger.info("🤖 AI 大脑已进入休眠。")

    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol

        if symbol not in self.history:
            self.history[symbol] = deque(maxlen=self.window_size)
            self.is_thinking[symbol] = False
            self.is_holding[symbol] = False

        # 核心改动：存储完整的实体对象，以便获取 volume 等多维数据
        self.history[symbol].append(event.entity)

        if len(self.history[symbol]) == self.window_size and not self.is_thinking[symbol]:
            self.is_thinking[symbol] = True 
            asyncio.create_task(self.think_and_decide(symbol, list(self.history[symbol])))

    async def think_and_decide(self, symbol: str, entities: list[StockEntity]) -> None:
        try:
            logger.info(f"🤔 [AI 思考中] 正在进行特征计算并深度推理 {symbol} ...")
            
            # ==========================================
            # 💡 特征工程 (Feature Engineering)
            # ==========================================
            prices = [e.price for e in entities]
            volumes = [e.volume for e in entities if e.volume is not None]
            
            current_price = prices[-1]
            start_price = prices[0]
            
            # 1. 区间收益率 (Momentum)
            price_change_pct = ((current_price - start_price) / start_price) * 100
            
            # 2. 简单移动平均线 (SMA)
            sma = sum(prices) / len(prices)
            sma_status = "高于均线 (多头排列)" if current_price > sma else "低于均线 (空头排列)"
            
            # 3. 成交量异动侦测 (Volume Spike)
            avg_vol = sum(volumes) / len(volumes) if volumes else 0
            current_vol = volumes[-1]
            vol_spike = "发生显著放量" if current_vol > avg_vol * 1.5 else "成交量平稳"

            # 4. 构造高密度量化提示词 (Prompt Engineering)
            prompt = (
                f"你是一个华尔街顶级的量化交易 AI 智能体，精通技术分析与微观结构。\n"
                f"当前交易标的: {symbol}\n"
                f"【状态上下文】\n"
                f"- 你的当前持仓状态: {'已持有' if self.is_holding[symbol] else '空仓'}\n\n"
                f"【量价特征指标 (近 {self.window_size} 个周期)】\n"
                f"- 当前最新价: {current_price:.2f}\n"
                f"- 价格序列: {prices}\n"
                f"- 区间涨跌幅: {price_change_pct:.2f}%\n"
                f"- 均线系统: 当前价格 {sma_status} (SMA值: {sma:.2f})\n"
                f"- 动能异动: 最后一次成交 {vol_spike} (最新量: {current_vol}, 平均量: {avg_vol:.0f})\n\n"
                f"请结合以上多维量价特征，分析多空动能。严格按照以下 JSON 格式输出决策（action 只能是 BUY, SELL, 或 HOLD）：\n"
                '{"action": "BUY", "confidence": 0.9, "reason": "你的推理逻辑"}'
            )

            # 网络请求逻辑
            if self.session is None:
                raise RuntimeError("❌ Session 未初始化")

            if self.api_key == "your_api_key":
                # Mock 降级
                await asyncio.sleep(1.5) 
                result = {"action": "HOLD", "confidence": 0.5, "reason": "Mock"}
            else:
                headers = {
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                }
                payload = {
                    "model": self.model_name,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1, 
                    "response_format": {"type": "json_object"} 
                }
                async with self.session.post(self.api_url, headers=headers, json=payload) as resp:
                    resp.raise_for_status()
                    data = await resp.json()
                    content = data["choices"][0]["message"]["content"]
                    result = json.loads(content)

            # 解析执行
            action_str = result.get("action", "HOLD")
            reason = result.get("reason", "No reason provided")
            logger.info(f"💡 [AI 决策] {symbol} 最终裁决: {action_str} | 深度理由: {reason}")

            if action_str == "BUY" and not self.is_holding[symbol]:
                self.is_holding[symbol] = True
                self.event_bus.publish(SignalEvent(
                    event_id=f"AI_BUY_{symbol}_{int(datetime.now().timestamp())}",
                    source_plugin="AIAgentStrategy",
                    symbol=symbol,
                    action=ActionType.BUY,
                    suggested_quantity=100,
                    rationale=reason
                ))
                
            elif action_str == "SELL" and self.is_holding[symbol]:
                self.is_holding[symbol] = False
                self.event_bus.publish(SignalEvent(
                    event_id=f"AI_SELL_{symbol}_{int(datetime.now().timestamp())}",
                    source_plugin="AIAgentStrategy",
                    symbol=symbol,
                    action=ActionType.SELL,
                    suggested_quantity=100,
                    rationale=reason
                ))

        except Exception as e:
            logger.error(f"❌ AI 大脑推理异常 [{symbol}]: {e}", exc_info=True)
        finally:
            self.history[symbol].clear()
            self.is_thinking[symbol] = False