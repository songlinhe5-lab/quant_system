import logging
from datetime import datetime
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

class SystemContext:
    """
    全局系统上下文 (System Context)
    在整个系统生命周期中流转，用于向各个插件注入全局配置和共享资源。
    """
    # 🚨 给 Pylance 看的显式类型声明：明确宣告 config 的存在和类型
    config: Dict[str, Any]
    _is_halted: bool
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config: Dict[str, Any] = config if config is not None else {}
        self._is_halted = False  # 全局熔断开关

    def is_halted(self) -> bool:
        """检查系统是否处于熔断状态"""
        return self._is_halted

    def set_halt(self, status: bool):
        """设置熔断状态"""
        self._is_halted = status
        if status:
            logger.warning("🚨 系统全局熔断已触发！所有写操作将拦截。")

    @property
    def clock(self):
        """统一时钟访问 (未来可扩展为虚拟回测时钟)"""
        return datetime