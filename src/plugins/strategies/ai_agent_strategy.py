import logging
import json
import os
import time
import asyncio
from datetime import datetime, timezone, timedelta
import aiohttp
from typing import List, Dict, Any, Optional

from src.core.component import BaseComponent
from src.core.models import (
    HistoryDataRequestEvent, MarketHistoryEvent, StockEntity, SubscribeRequestEvent, 
    TickEvent, SignalEvent, ActionType, FillEvent  # 💡 新增 FillEvent 引入
)
from src.plugins.strategies.feature_engine import FeatureEngine

logger = logging.getLogger("AIAgentStrategy")

class AIAgentStrategy(BaseComponent):
    """
    机构级 AI 量化大脑 (DeepSeek 驱动版)
    引入状态感知：自带内部账本与信号冷却期，防止高频重复发单。
    """
    
    def on_init(self) -> None:
        # ==========================================
        # 🌟 1. 配置寻址与初始化
        # ==========================================
        self.watch_list: List[str] = self.context.config.get("system", {}).get("watch_list", ["HK.00700", "HK.03690", "HK.00772"])
        strategy_config = self.context.config.get("plugin_configs", {}).get("AIAgentStrategy", {})
        
        self.poll_interval = strategy_config.get("poll_interval", 300) 
        self.model_name = strategy_config.get("model_name", "deepseek-chat")
        
        # 限制单票最大持仓量
        self.max_position_limit = strategy_config.get("max_position_limit", 100)
        # 信号冷却时间 (秒)
        self.signal_cooldown = strategy_config.get("signal_cooldown", 60.0)
        
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.api_url = "https://api.deepseek.com/chat/completions"
        self.session: Optional[aiohttp.ClientSession] = None
        
        # ==========================================
        # 🧠 2. 核心状态与特征引擎
        # ==========================================
        self.feature_engine = FeatureEngine(max_window=20)
        
        self.latest_features: Dict[str, dict] = {sym: {} for sym in self.watch_list}
        self.is_thinking: Dict[str, bool] = {sym: False for sym in self.watch_list}
        
        # 🚨 新增：内部持仓状态与发单时间戳缓存
        self.positions: Dict[str, int] = {sym: 0 for sym in self.watch_list}
        self.last_signal_time: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        
        self.is_running = False
        self._pulse_task: Optional[asyncio.Task] = None

    async def startup(self) -> None:
        if not self.api_key:
            logger.error("🚨 致命错误：未配置 DEEPSEEK_API_KEY 环境变量！AI 大脑将被永久锁定。")
            return
            
        self.is_running = True
        self.session = aiohttp.ClientSession()
        
        # 挂载总线监听
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history)
        # 💡 挂载成交监听，用于更新内部仓位
        self.event_bus.subscribe(FillEvent, self.on_fill)
        
        logger.info(f"🤖 AI 量化大脑已唤醒 | 模型: {self.model_name} | 思考周期: {self.poll_interval}s")
        logger.info(f"🎯 AI 锁定目标池: {self.watch_list}，天线已完全展开...")
        
        await asyncio.sleep(1.0)
        
        for sym in self.watch_list:
            self.event_bus.publish(HistoryDataRequestEvent(
                event_id=f"history_req_{sym}_{int(time.time())}",
                symbol=sym, timeframe="5M", limit=100
            ))
            
        self.event_bus.publish(SubscribeRequestEvent(
            event_id=f"subscribe_req_{int(time.time())}", 
            symbols=self.watch_list
        ))
        
        self._pulse_task = asyncio.create_task(self._pulse_loop())

    async def shutdown(self) -> None:
        self.is_running = False
        if self._pulse_task and not self._pulse_task.done():
            self._pulse_task.cancel()
        if self.session and not self.session.closed:
            await self.session.close()
        logger.info("🤖 AI 量化大脑已安全切断云端连接，进入深度休眠。")

    # ==========================================
    # ⚡ 神经元 1：感知层 (Tick 驱动与持仓同步)
    # ==========================================
    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if symbol not in self.watch_list: 
            return
            
        latest = event.entity
        if latest.price <= 0 or not latest.volume or latest.volume <= 0:
            return
            
        features = self.feature_engine.push_and_extract(latest)
        if features:
            features["current_price"] = latest.price
            self.latest_features[symbol] = features

    async def on_market_history(self, event: MarketHistoryEvent):
        if event.symbol not in self.watch_list:
            return
            
        if hasattr(self.feature_engine, "bulk_load"):
             self.feature_engine.bulk_load(event.symbol, event.data)
        
        if event.data:
            latest_mock_tick = StockEntity(
                timestamp=event.data[-1].get("timestamp", 0),
                symbol=event.symbol,
                price=event.data[-1].get("close_price", 0.0),
                volume=event.data[-1].get("volume", 0),
            )
            features = self.feature_engine.push_and_extract(latest_mock_tick)
            if features:
                features["current_price"] = latest_mock_tick.price
                self.latest_features[event.symbol] = features
                
        logger.info(f"🔋 [记忆重载] {event.symbol} 的 {len(event.data)} 个历史切片已熔铸至海马体！")

    # 🚨 新增：接管 FillEvent，让 AI 知道自己买进去了
    async def on_fill(self, event: FillEvent) -> None:
        symbol = event.symbol
        if symbol in self.positions:
            if event.action == ActionType.BUY:
                self.positions[symbol] += event.filled_quantity
                logger.info(f"💼 [大脑内账] {symbol} 买入成交 {event.filled_quantity}，当前持有: {self.positions[symbol]}")
            elif event.action == ActionType.SELL:
                self.positions[symbol] -= event.filled_quantity
                logger.info(f"💼 [大脑内账] {symbol} 卖出成交 {event.filled_quantity}，当前持有: {self.positions[symbol]}")

    # ==========================================
    # 🧠 神经元 2：思考层 (Timer 驱动的心跳)
    # ==========================================
    async def _pulse_loop(self):
        while self.is_running:
            await asyncio.sleep(self.poll_interval)
            
            if not self._is_market_open():
                continue
                
            for symbol in self.watch_list:
                if self.is_thinking.get(symbol, False):
                    continue
                    
                features = self.latest_features.get(symbol)
                if not features: 
                    continue
                
                logger.info(f"⏳ [ 周期性脉冲 ] {self.poll_interval}秒锚点到达，正在对 {symbol} 进行全息切片扫描...")
                
                self.is_thinking[symbol] = True
                asyncio.create_task(self._think_and_act(symbol, features.copy()))

    async def _think_and_act(self, symbol: str, features: Dict[str, Any]):
        try:
            decision = await self._call_llm(symbol, features)
            await self._process_decision(symbol, decision, features)
        except Exception as e:
            logger.error(f"❌ 对 {symbol} 的 AI 思考过程发生异常: {e}")
        finally:
            self.is_thinking[symbol] = False 

    # ==========================================
    # 🗣️ 神经元 3：大模型交涉与 JSON 炼丹
    # ==========================================
    async def _call_llm(self, symbol: str, features: Dict[str, Any]) -> Dict[str, Any]:
        if not self.session: 
            return {"action": "HOLD", "reason": "No Session", "confidence": 0}

        system_prompt = (
            "You are an elite quantitative trading AI operating on a 5-minute timeframe. "
            "1. You have sufficient data; NEVER complain about lack of data points. "
            "2. Volume surges at market open are normal institutional behaviors, not anomalies. "
            "3. Analyze MA, MACD, and Momentum strictly to decide the trend. "
            "You MUST output your response purely as a valid JSON object. "
            "The structure must be exactly: {\"action\": \"BUY\"|\"SELL\"|\"HOLD\", \"reason\": \"<your logic>\", \"confidence\": <0-100>}"
        )
        
        user_prompt = f"Target Asset: {symbol}\nCurrent Market Features: {json.dumps(features, indent=2)}"

        headers = {
            "Authorization": f"Bearer {self.api_key}", 
            "Content-Type": "application/json"
        }
        
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt}, 
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.1, 
            "response_format": {"type": "json_object"} 
        }

        try:
            async with self.session.post(
                self.api_url,
                headers=headers,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=20)
            ) as response:
                if response.status != 200:
                    err_msg = await response.text()
                    logger.error(f"🚨 API 异常: HTTP {response.status} - {err_msg}")
                    return {"action": "HOLD", "reason": "API Error", "confidence": 0}
                    
                data = await response.json()
                content = data["choices"][0]["message"]["content"].strip()
                return json.loads(content)
                
        except asyncio.TimeoutError:
            logger.warning(f"⚠️ 对 {symbol} 的 DeepSeek 请求超时 (Timeout)，当前脉冲已放弃。")
            return {"action": "HOLD", "reason": "Timeout", "confidence": 0}
        except json.JSONDecodeError:
            logger.error(f"❌ 大模型返回了非标准 JSON 格式，解析崩坏: {content}")
            return {"action": "HOLD", "reason": "JSON Parse Error", "confidence": 0}
        except Exception as e:
            logger.error(f"❌ 大模型交互断裂: {e}")
            return {"action": "HOLD", "reason": str(e), "confidence": 0}

    # ==========================================
    # 🎯 神经元 4：决策解析与信号发射 (含状态校验)
    # ==========================================
    async def _process_decision(self, symbol: str, decision: Dict[str, Any], features: Dict[str, Any]):
        action_str = str(decision.get("action", "HOLD")).upper()
        reason = str(decision.get("reason", "No reason provided"))
        
        try:
            confidence = float(decision.get("confidence", 0.0))
        except ValueError:
            confidence = 0.0
            
        decision_color = "🟢" if action_str == "BUY" else "🔴" if action_str == "SELL" else "⚪"
        
        logger.info(
            f"🧠 [ 意识流转译 | 标的: {symbol} ]\n"
            f"   ├─ 潜意识置信度: {confidence}%\n"
            f"   ├─ 逻辑推理回放: 「{reason}」\n"
            f"   └─ 最终神经指令: {decision_color} 执行 {action_str} 协议"
        )
        
        if action_str in ["BUY", "SELL"] and confidence >= 70.0:
            current_price = features.get("current_price", 0.0) 
            if current_price <= 0: 
                return
            
            # 1. 规整价格精度 (解决之前报错的价格精度问题)
            current_price = round(float(current_price), 3)
            
            # 🚨 2. 引入懒加载缓存：获取动态 Lot Size 进行股数规整
            lot_sizes_cache = getattr(self.context, 'lot_sizes', {})
            symbol_lot_size = lot_sizes_cache.get(symbol, 100) # 兜底 100 股
            
            # 你的基础意向发单量 (比如你在 __init__ 里配置的 100)
            target_quantity = getattr(self, 'max_position_limit', 100) 
            
            # 💡 核心对齐算法：强行对齐到"一手"的倍数 (凑齐最低消费，拒绝碎股)
            # 例如 HK.00772 意向买 100，一手是 200。 max(1, round(100/200)) * 200 = 200
            aligned_quantity = max(1, round(target_quantity / symbol_lot_size)) * symbol_lot_size
                
            # 🚨 前置风控 1：信号冷却锁 (防飞行中订单拥堵)
            now = time.time()
            last_time = self.last_signal_time.get(symbol, 0.0)
            if now - last_time < self.signal_cooldown:
                logger.debug(f"⏳ {symbol} 处于策略发射冷却期，主动截断冗余 {action_str} 信号。")
                return
                
            # 🚨 前置风控 2：持仓硬性锁 (防爆仓)
            current_pos = self.positions.get(symbol, 0)
            if action_str == "BUY" and current_pos >= self.max_position_limit:
                logger.info(f"🛑 {symbol} 已达到目标上限仓位 ({current_pos})，系统主动休眠 BUY 指令。")
                return
            if action_str == "SELL" and current_pos <= 0:
                logger.info(f"🛑 {symbol} 底仓不足 ({current_pos})，系统主动休眠 SELL 指令。")
                return

            # 更新发射时间戳
            self.last_signal_time[symbol] = now
            
            sig = SignalEvent(
                event_id=f"SIG_{symbol}_{int(time.time())}",
                source_plugin="AIAgentStrategy",
                symbol=symbol,
                action=ActionType.BUY if action_str == "BUY" else ActionType.SELL,
                suggested_quantity=self.max_position_limit, 
                confidence_score=confidence,
                rationale=json.dumps({"reason": reason, "features": features}, ensure_ascii=False),
                price=current_price
            )
            self.event_bus.publish(sig)
            logger.warning(f"⚡ [AI 执行协议] {symbol} {action_str} 信号已出膛，送往风控管线！")

    def _is_market_open(self) -> bool:
        tz_utc_8 = timezone(timedelta(hours=8))
        now = datetime.now(tz_utc_8)
        if now.weekday() >= 5: 
            return False
        current_time_int = now.hour * 100 + now.minute
        return (930 <= current_time_int <= 1200) or (1300 <= current_time_int <= 1600)