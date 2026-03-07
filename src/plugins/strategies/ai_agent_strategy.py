import logging
import json
import os
import time
import aiohttp
from typing import List, Dict, Any, Optional

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import TickEvent, SignalEvent, ActionType
from src.plugins.strategies.feature_engine import FeatureEngine

logger = logging.getLogger("ai_agent_strategy")

class AIAgentStrategy:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        params = self.context.config.get("strategy_params", {})
        self.watch_list: List[str] = params.get("watch_list", [])
        
        # 🟢 AI 大脑专属的特征引擎，它会自己记住所有股票的历史窗口！
        self.feature_engine = FeatureEngine(max_window=20)
        
        # 🌟 终极起搏器状态管理
        self.last_ai_call_time: Dict[str, float] = {}  # 记录上次唤醒 AI 的绝对时间戳
        self.last_candle_window: Dict[str, int] = {}   # 记录当前处理的 5 分钟 K 线窗口 ID
        self.last_price_map: Dict[str, float] = {}     # 用于计算瞬间爆发波动的基准价
        
        # 👇 新增一个真实的系统计步器
        # self.tick_counts: Dict[str, int] = {}
        
        # ⚠️ 注意：这里彻底删除了 self.market_data 和 self.window_size
        
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.api_url = "https://api.deepseek.com/chat/completions"
        self.model_name = "deepseek-chat"
        self.session: Optional[aiohttp.ClientSession] = None

    async def startup(self) -> None:
        if not self.api_key:
            logger.warning("⚠️ 未配置 DEEPSEEK_API_KEY，AI 大脑调用可能会失败！")
        self.session = aiohttp.ClientSession()
        self.event_bus.subscribe(TickEvent, self.on_tick)
        logger.info(f"🤖 AI 量化大脑已唤醒 (特征引擎驱动版) | 模型: {self.model_name}")

    async def shutdown(self) -> None:
        if self.session and not self.session.closed:
            await self.session.close()
        logger.info("🤖 AI 量化大脑已安全进入休眠。")

    # ⚠️ 注意：这里彻底删除了旧的 _calculate_features 方法，全部外包给 FeatureEngine

    async def _call_llm(self, symbol: str, features: Dict[str, Any]) -> Dict[str, Any]:
        if self.session is None:
            return {"action": "HOLD", "reason": "Session error", "confidence": 0}

        # 👇 给 AI 洗脑，禁止它抱怨数据少和波动大！
        system_prompt = (
            "你是一个冷酷的高频量化AI。注意以下规则：\n"
            "1. 当前是5分钟级短线交易，20个数据点已完全足够，绝对不要抱怨数据量不足！\n"
            "2. 美股开盘时成交量激增(volume_surge)几十倍是正常现象，代表主力资金活跃，绝不是数据异常！\n"
            "3. 遇到上述情况请果断根据均线和动量顺势交易。\n"
            "必须输出合法JSON: {\"action\": \"BUY\"|\"SELL\"|\"HOLD\", \"reason\": \"...\", \"confidence\": 0-100}"
        )
        
        # 特征引擎吐出来的已经是极其漂亮的自然语言结构了，直接转 JSON 喂进去
        user_prompt = f"当前标的: {symbol}\n多维特征: {json.dumps(features, indent=2, ensure_ascii=False)}"

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model_name,
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            "temperature": 0.1,
            "response_format": {"type": "json_object"}
        }

        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with self.session.post(self.api_url, headers=headers, json=payload, timeout=timeout) as response:
                if response.status == 401:
                    logger.error("❌ [API 鉴权失败] 你的 DEEPSEEK_API_KEY 无效或已过期！请检查 .env 文件。")
                    return {"action": "HOLD", "reason": "Auth Failed", "confidence": 0}
                elif response.status != 200:
                    return {"action": "HOLD", "reason": f"API Error {response.status}", "confidence": 0}
                result = await response.json()
                return json.loads(result["choices"][0]["message"]["content"])
        except Exception as e:
            return {"action": "HOLD", "reason": str(e), "confidence": 0}

    async def on_tick(self, event: TickEvent) -> None:
        symbol = event.entity.symbol
        if self.watch_list and symbol not in self.watch_list:
            return
            
        latest = event.entity
        
        # 🚨 防腐层前置拦截：烂数据连引擎的门都不让进
        if latest.price <= 0 or latest.volume is None or latest.volume <= 0:
            # 把 logger.error 换成 logger.warning 或者 logger.debug
            logger.warning(f"⚠️ [防腐层过滤] 剔除 {symbol} 的无量空涨脏数据 (价:{latest.price}, 量:{latest.volume})")
            return
        
        # 1. 塞入数据并提取特征
        features = self.feature_engine.push_and_extract(latest)
        current_points = features["data_points_collected"]
        current_price = latest.price
        
        if current_points < 3:
            self.last_price_map[symbol] = current_price
            return

        # ==========================================
        # 🛡️ 漏斗一层：10秒绝对冷却装甲 (Rate Limiting)
        # ==========================================
        current_ts = time.time()
        last_call_time = self.last_ai_call_time.get(symbol, 0.0)
        
        if current_ts - last_call_time < 10.0:
            # 还在冷却期内，即使天塌下来也得忍着，保护 API 和资金安全
            self.last_price_map[symbol] = current_price
            return

        # ==========================================
        # 🎯 漏斗二层：双轨触发器 (Time + Anomaly)
        # ==========================================
        trigger_reason = None
        
        # 轨 A：时间驱动 (5分钟收线检测)
        # 将当前时间戳整除 300，得到唯一的 5 分钟窗口 ID
        current_window_id = int(current_ts // 300)
        last_window_id = self.last_candle_window.get(symbol, 0)
        
        if current_window_id > last_window_id:
            trigger_reason = f"⏳ 5分钟K线收线 (Window: {current_window_id})"
            self.last_candle_window[symbol] = current_window_id
            
        # 轨 B：异常驱动 (极端行情检测)
        else:
            last_price = self.last_price_map.get(symbol, current_price)
            price_change_pct = abs(current_price - last_price) / last_price
            
            # 假设极度异动：单次 Tick 价格跳动超过 0.5%，或者特征引擎报告了 volume_surge
            is_price_jump = price_change_pct > 0.005 
            is_volume_surge = features.get("volume_surge", False) # 依赖你的特征引擎输出
            
            if is_price_jump or is_volume_surge:
                trigger_reason = f"🚨 极端异动捕捉 (跳空: {price_change_pct*100:.2f}%, 放量: {is_volume_surge})"

        # 更新基准价
        self.last_price_map[symbol] = current_price
        
        # ==========================================
        # 🧠 漏斗三层：满足触发条件，唤醒 AI！
        # ==========================================
        if trigger_reason:
            # logger.info(f"🤔 [{symbol}] 满足 AI 唤醒条件 | 原因: {trigger_reason}")
            # 把它改成第一人称的“苏醒”感
            if "极端异动" in trigger_reason:
                logger.info(f"⚡ [ 神经中枢震荡 ] 探测到 {symbol} 异常波动... 视觉皮层正在接入最新特征矩阵... [唤醒源: 异动]")
            else:
                logger.info(f"⏳ [ 周期性脉冲 ] 5分钟时间锚点已到达，正在对 {symbol} 进行全息切片扫描... [唤醒源: 时钟]")
            
            # 💥 锁定冷却时间
            self.last_ai_call_time[symbol] = current_ts
            
            decision = await self._call_llm(symbol, features)
            
            action_str = decision.get("action", "HOLD").upper()
            reason = decision.get("reason", "No reason provided")
            confidence = float(decision.get("confidence", 50))
            
            # logger.info(f"💡 [AI 决策] {symbol}: {action_str} | 置信度: {confidence}% | 理由: {reason}")
            # 把干瘪的理由转化为 AI 的第一人称“思考过程”
            decision_color = "🟢" if action_str == "BUY" else "🔴" if action_str == "SELL" else "⚪"
            
            # 模拟意识流输出
            logger.info(
                f"🧠 [ 意识流转译 | 标的: {symbol} ]\n"
                f"   ├─ 潜意识置信度: {confidence}%\n"
                f"   ├─ 逻辑推理回放: 「{reason}」\n"
                f"   └─ 最终神经指令: {decision_color} 执行 {action_str} 协议"
            )
            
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
                    rationale=rationale_str,
                    price=features["current_price"] # 👈 优雅地把当时做决定的价格传出去！
                )
                self.event_bus.publish(sig)