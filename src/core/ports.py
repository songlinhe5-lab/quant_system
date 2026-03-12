"""
系统核心接口契约 (Core Ports / Interfaces)
使用 Protocol 定义鸭子类型。
此处仅保留绝对的“业务无关”基础设施契约 (Infrastructure)。
任何与交易、行情、资管、AI 相关的接口全部下放至 plugins 目录定义。
"""
from datetime import datetime
from typing import Protocol, runtime_checkable

# ==========================================
# 🔌 核心基座契约
# ==========================================
@runtime_checkable
class IPlugin(Protocol):
    """
    所有插件的基础契约 (The Root Protocol)
    规定了微内核架构下的异步生命周期钩子。任何业务组件都必须实现它。
    """
    async def startup(self) -> None: ...
    async def shutdown(self) -> None: ...

# ==========================================
# ⏱️ 基础设施契约 (Infrastructure)
# ==========================================
@runtime_checkable
class IClock(Protocol):
    """时间主宰契约 (用于无缝切换实盘与回测)"""
    @property
    def now(self) -> datetime:
        """获取当前系统/回测时间"""
        ...
        
    async def sleep(self, seconds: float):
        """
        休眠等待。
        - 实时模式下：真正阻塞等待 N 秒。
        - 回测模式下：瞬间跳过，仅出让协程控制权。
        """
        ...