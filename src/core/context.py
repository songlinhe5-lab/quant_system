import logging
from datetime import datetime
from typing import Any, Dict, Optional

from src.core.ports import IPlugin

logger = logging.getLogger(__name__)

class SystemContext:
    """
    全局系统上下文 (System Context)
    在整个系统生命周期中流转，用于向各个插件注入全局配置和共享资源。
    """
    # 🚨 给 Pylance 看的显式类型声明：明确宣告 config 的存在和类型
    config: Dict[str, Any]
    _is_halted: bool
    # 🚨 给 Pylance 看的类型声明：告诉它 clock 存在，并且是一个对象（满足 IClock 协议）
    clock: Any
    db: Any
    lot_sizes: Dict[str, int]
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config: Dict[str, Any] = config if config is not None else {}
        self._is_halted = False  # 全局熔断开关
        # 🔌 初始化为空，系统启动时 (Registry) 会把 RealTimeClock 或 SimulatedClock 挂载到这里
        self.clock = None
        self.db = None
        self.lot_sizes = {}
        # 🌟 终极寻址花名册：存放所有被实例化的插件，供 Gateway 等高级组件查阅
        # 格式: {"FutuStreamProvider": <Instance>, "MarketDataGateway": <Instance>}
        self.plugins: Dict[str, IPlugin] = {}

    def is_halted(self) -> bool:
        """检查系统是否处于熔断状态"""
        return self._is_halted

    def set_halt(self, status: bool):
        """设置熔断状态"""
        self._is_halted = status
        if status:
            logger.warning("🚨 系统全局熔断已触发！所有写操作将拦截。")
            
    @property
    def now(self):
        """提供统一的获取系统当前时间的快捷入口"""
        if self.clock:
            return self.clock.now
        import time
        return time.time()