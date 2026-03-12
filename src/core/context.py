import logging
from datetime import datetime
import time
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

class SystemContext:
    """
    全局系统上下文 (System Context)
    在整个系统生命周期中流转，用于向各个插件注入全局配置和共享资源。
    """
    config: Dict[str, Any]
    _is_halted: bool
    clock: Any
    lot_sizes: Dict[str, int]
    current_prices: Dict[str, float]
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config: Dict[str, Any] = config if config is not None else {}
        self._is_halted = False 
        self.clock = None
        self.lot_sizes = {}         
        self.current_prices = {}    

    def is_halted(self) -> bool:
        return self._is_halted

    def set_halt(self, status: bool):
        self._is_halted = status
        if status:
            logger.warning("🚨 系统全局熔断已触发！所有写操作将拦截。")
            
    @property
    def now(self) -> datetime:
        return self.clock.now if self.clock else datetime.now()

    @property
    def now_ts(self) -> float:
        if self.clock:
            return self.clock.now.timestamp()
        return time.time()