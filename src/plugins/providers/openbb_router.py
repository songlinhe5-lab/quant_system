import time
import json
import logging
import os
from typing import List, Dict

logger = logging.getLogger("openbb_router")

class ProviderRouter:
    def __init__(self, state_path: str = "data/provider_state.json"):
        self.state_path = state_path
        # 熔断器状态：{ "provider_name": timestamp }
        self._circuit_breakers: Dict[str, float] = {}
        self.COOL_DOWN_TIME = 86400  # 24小时
        self._load_state()

    def _load_state(self):
        """持久化：从磁盘加载熔断状态"""
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, 'r') as f:
                    self._circuit_breakers = json.load(f)
                logger.info("💾 已恢复历史熔断状态。")
            except Exception as e:
                logger.warning(f"⚠️ 无法加载状态文件: {e}")

    def _save_state(self):
        """持久化：保存熔断状态到磁盘"""
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        try:
            with open(self.state_path, 'w') as f:
                json.dump(self._circuit_breakers, f)
        except Exception as e:
            logger.error(f"❌ 无法保存状态文件: {e}")

    def get_priority_stack(self, symbol: str, endpoint: str = "quote") -> List[str]:
        """
        二维路由矩阵：根据【标的后缀】和【接口端点】动态分配 Provider 栈
        """
        is_asia = symbol.endswith((".SS", ".SZ", ".HK"))
        
        # 🚦 1. 实时快照 (Tick/Quote) 专用路由
        if endpoint == "quote":
            if is_asia:
                base_stack = ["akshare", "yfinance"]
            else:
                # 剔除 Polygon/AV，只保留支持 Quote 的高效源
                base_stack = ["fmp", "yfinance"]
                
        # 🚦 2. 历史K线 (Historical) 专用路由
        elif endpoint == "historical":
            if is_asia:
                base_stack = ["akshare", "yfinance"]
            else:
                # 历史数据是 Polygon 和 AlphaVantage 的主场
                base_stack = ["polygon", "alpha_vantage", "yfinance"]
                
        # 🚦 3. 宏观/基本面 (Fundamental/Macro) 专用路由
        elif endpoint == "macro":
            base_stack = ["fred"] # 专门查美债、CPI
            
        else:
            base_stack = ["yfinance"] # 绝对兜底

        # --- 熔断过滤逻辑 ---
        active_stack = []
        now = time.time()
        for p in base_stack:
            fail_time = self._circuit_breakers.get(p, 0)
            if now - fail_time > self.COOL_DOWN_TIME:
                active_stack.append(p)
            else:
                logger.debug(f"🔇 [{p}] 在 {endpoint} 路由中处于熔断冷却期")

        if "yfinance" not in active_stack and endpoint != "macro":
            active_stack.append("yfinance")
            
        return active_stack

    def mark_fail(self, provider: str):
        if provider != "yfinance":
            self._circuit_breakers[provider] = time.time()
            self._save_state()
            logger.error(f"🚨 [熔断激活] Provider [{provider}] 加入 24h 禁飞名单")