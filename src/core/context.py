import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class SystemContext:
    def __init__(self):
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