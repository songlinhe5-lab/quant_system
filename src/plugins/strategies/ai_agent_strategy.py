import logging
import json
import os
import time
from datetime import datetime, timezone, timedelta
import aiohttp
from typing import List, Dict, Any, Optional

from src.core.event_bus import EventBus
from src.core.context import SystemContext
from src.core.models import HistoryDataRequestEvent, MarketHistoryEvent, SubscribeRequestEvent, TickEvent, SignalEvent, ActionType
from src.plugins.strategies.feature_engine import FeatureEngine

logger = logging.getLogger("ai_agent_strategy")

class AIAgentStrategy:
    def __init__(self, event_bus: EventBus, context: SystemContext):
        self.event_bus = event_bus
        self.context = context
        
        # ==========================================
        # 🌟 1. 配置寻址：抛弃旧参数，拥抱单点真理
        # ==========================================
        # [全局统御] 从系统层获取唯一的观察标的池
        self.watch_list: List[str] = self.context.config.get("system", {}).get("watch_list", [])
        
        # [私有结界] 从插件专属配置获取 AI 运行参数
        strategy_config = self.context.config.get("plugin_configs", {}).get("AIAgentStrategy", {})
        self.poll_interval = strategy_config.get("poll_interval", 3)
        self.model_name = strategy_config.get("model_name", "deepseek-chat")
        
        # 敏感信息优先从环境变量读取
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.api_url = "https://api.deepseek.com/chat/completions"
        self.session: Optional[aiohttp.ClientSession] = None
        
        # ==========================================
        # 🧠 2. 核心特征与时序引擎
        # ==========================================
        # AI 大脑专属的特征引擎，它会自己记住所有股票的历史窗口
        self.feature_engine = FeatureEngine(max_window=20)
        
        # ==========================================
        # ⏱️ 3. 运行时状态管理 (预分配内存槽位)
        # ==========================================
        # 💡 架构师魔法：既然已知 watch_list，直接用字典推导式初始化所有标的，彻底消灭 KeyError！
        
        # 终极起搏器状态
        self.last_ai_call_time: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        self.last_candle_window: Dict[str, int] = {sym: 0 for sym in self.watch_list}
        self.last_price_map: Dict[str, float] = {sym: 0.0 for sym in self.watch_list}
        
        # 缓存与记忆区
        self._tick_buffer: Dict[str, list] = {sym: [] for sym in self.watch_list}      # 暂存 5 分钟内的 Tick
        self.data_window: Dict[str, list[float]] = {sym: [] for sym in self.watch_list} # 短期工作记忆区
        
        # 内部虚拟账本记录（如果系统有全局 Portfolio，此处的独立记录可视作策略级别的冗余账本）
        self.positions: Dict[str, int] = {sym: 0 for sym in self.watch_list}

    async def startup(self) -> None:
        if not self.api_key:
            logger.warning("⚠️ 未配置 DEEPSEEK_API_KEY，AI 大脑调用可能会失败！")
        self.session = aiohttp.ClientSession()
        self.event_bus.subscribe(TickEvent, self.on_tick)
        self.event_bus.subscribe(MarketHistoryEvent, self.on_market_history) # 🌟 监听记忆重载事件
        
        # ==========================================
        # 🌟 核心寻址：从全局配置字典中精准读取标的池
        # ==========================================
        target_symbols = self.context.config.get("system", {}).get("watch_list", [])
        
        if not target_symbols:
            logger.error("❌ 致命缺陷：系统未配置 system.watch_list！AI 策略将无所事事。")
            return
            
        logger.info(f"🤖 AI 量化大脑已唤醒 (特征引擎驱动版) | 模型: {self.model_name}")
        logger.info(f"🎯 AI 锁定目标池: {target_symbols}，准备下达侦察指令...")
        
        # 🌟 架构师保险：等待 1 秒，确保所有网关、路由、底层 Provider 都已完成总线监听器的挂载
        import asyncio
        await asyncio.sleep(1.0)
        
        # 1. 下达“冷启动历史 K 线拉取”指令 (FeatureEngine 预热)
        for sym in target_symbols:
            self.event_bus.publish(HistoryDataRequestEvent(
                event_id=f"history_req_{sym}_{int(time.time())}",
                symbol=sym,
                timeframe="5M",  # 看 5 分钟线
                limit=100        # 要 100 根
            ))
            
        # 2. 下达“实盘数据流监听”指令 (让 Futu 吐 Tick，让 AKShare 吐新闻)
        self.event_bus.publish(SubscribeRequestEvent(
            event_id="subscribe_req_1",
            symbols=target_symbols
        ))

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
        # 最好使用富途底层推过来的真实交易时间戳
        current_ts = latest.timestamp 
        current_price = latest.price
        
        # 🚨 防腐层前置拦截：烂数据连引擎的门都不让进
        if current_price <= 0 or latest.volume is None or latest.volume <= 0:
            # 换成 debug，防止日志刷屏
            logger.debug(f"⚠️ [防腐层过滤] 剔除 {symbol} 的无量空涨脏数据 (价:{current_price}, 量:{latest.volume})")
            return
        
        # 🌟 0. 初始化该标的的海马体记忆区
        if symbol not in self.data_window:
            self.data_window[symbol] = []
        
        # 1. 塞入数据并提取特征
        features = self.feature_engine.push_and_extract(latest)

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
        
        # 💡 核心改造：当时间跨越 5 分钟边界时，进行 K 线收盘并更新记忆！
        if last_window_id > 0 and current_window_id > last_window_id:
            trigger_reason = f"⏳ 5分钟K线收线 (Window: {current_window_id})"
            
            # 将收盘价推入滑动记忆窗口
            self.data_window[symbol].append(current_price)
            # 永远维持最新的 20 根 K 线
            if len(self.data_window[symbol]) > 20:
                self.data_window[symbol].pop(0)
                
        self.last_candle_window[symbol] = current_window_id
            
        # 轨 B：异常驱动 (极端行情检测)
        if not trigger_reason:
            last_price = self.last_price_map.get(symbol, current_price)
            price_change_pct = abs(current_price - last_price) / last_price if last_price > 0 else 0.0
            
            is_price_jump = price_change_pct > 0.005 
            is_volume_surge = features.get("volume_surge", False) 
            
            if is_price_jump or is_volume_surge:
                trigger_reason = f"🚨 极端异动捕捉 (跳空: {price_change_pct*100:.2f}%, 放量: {is_volume_surge})"

        # 更新基准价
        self.last_price_map[symbol] = current_price
        
        # ==========================================
        # 🧠 漏斗三层：记忆校验，满足条件唤醒 AI！
        # ==========================================
        # 💡 核心改造：如果海马体里连 3 根 K 线的记忆都没有，强行挂起，继续收集
        # 因为我们有热机代码，正常启动时这里会瞬间 >= 20，直接放行！
        if len(self.data_window[symbol]) < 3:
            return
        
        if trigger_reason:
            # logger.info(f"🤔 [{symbol}] 满足 AI 唤醒条件 | 原因: {trigger_reason}")
            # 把它改成第一人称的“苏醒”感
            if "极端异动" in trigger_reason:
                logger.info(f"⚡ [ 神经中枢震荡 ] 探测到 {symbol} 异常波动... 视觉皮层正在接入最新特征矩阵... [唤醒源: 异动]")
            else:
                logger.info(f"⏳ [ 周期性脉冲 ] 5分钟时间锚点已到达，正在对 {symbol} 进行全息切片扫描... [唤醒源: 时钟]")
            
            # 💥 锁定冷却时间
            self.last_ai_call_time[symbol] = current_ts
            
            # 🛡️ 新增：防吸费生物钟拦截
            if not self._is_market_open():
                logger.debug(f"💤 [休眠锁] 当前处于休市期，AI 拒绝消耗 Token 唤醒，保持缄默。")
                return
            
            # 🌟 极其重要：把海马体里那 20 根 K 线和现价，一起打包给大模型！
            features["recent_prices"] = self.data_window[symbol]
            features["current_price"] = current_price
            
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
                    price=current_price
                )
                self.event_bus.publish(sig)
                
    # 新增一个极其干净的回调函数
    async def on_market_history(self, event: MarketHistoryEvent):
        """接收到外部提供的数据切片，直接注入海马体"""
        # 将接收到的历史价格直接塞入数据窗口
        self.data_window[event.symbol] = event.closes
        logger.info(f"🔋 [记忆重载] 纯粹大脑已接收 {event.symbol} 的 {len(event.closes)} 个历史切片！")
        
    def _is_market_open(self) -> bool:
        """智能生物钟：判断当前是否处于真实交易时间 (以港股为例)"""
        # 强制使用 UTC+8 时区，防止云服务器时区错乱导致判断失误
        tz_utc_8 = timezone(timedelta(hours=8))
        now = datetime.now(tz_utc_8)
        
        # 1. 拦截周末 (0是周一，5是周六，6是周日)
        if now.weekday() >= 5:
            return False
            
        # 2. 转换当前时间为 HHMM 整数格式 (如 14:30 变成 1430)
        current_time_int = now.hour * 100 + now.minute
        
        # 3. 港股交易时间：早盘 09:30-12:00，午盘 13:00-16:00
        is_morning = 930 <= current_time_int <= 1200
        is_afternoon = 1300 <= current_time_int <= 1600
        
        return is_morning or is_afternoon