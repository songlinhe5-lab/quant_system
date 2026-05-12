import logging
from datetime import datetime
import time
from typing import TYPE_CHECKING, Any, Dict, Optional

# 🌟 核心基础设施接口
from src.core.llm.base_provider import BaseLLMProvider
from src.core.ports import IClock
# 🌟 业务领域接口 (依赖倒置)
from src.plugins.domain_ports import IPortfolioService

# 🌟 使用 TYPE_CHECKING 避免循环导入，仅用于类型注解
if TYPE_CHECKING:
    from src.core.llm.base_provider import BaseLLMProvider
    from src.plugins.domain_ports import IPortfolioService

logger = logging.getLogger(__name__)

class SystemContext:
    """
    全局系统上下文 (System Context)
    在整个系统生命周期中流转，用于向各个插件注入全局配置和共享资源。
    """
    config: Dict[str, Any]
    plugins: Dict[str, Any]  # 🌟 插件实例注册表 (Plugin Registry)
    _is_halted: bool
    clock: Optional[IClock]
    lot_sizes: Dict[str, int]
    current_prices: Dict[str, float]
    
    # 🌟 服务挂载槽位 (Service Locator)
    # 类型是抽象业务接口，默认为 None。系统内核不依赖具体的 MemoryPortfolio 类！
    portfolio: Optional[IPortfolioService]
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config: Dict[str, Any] = config if config is not None else {}
        self._is_halted = False 
        self.clock = None
        self.lot_sizes = {}         
        self.current_prices = {}    
        
        # 初始化为空，等待具体的资管插件在 startup 时主动挂载自身
        self.portfolio = None
        
        
        # ==========================================
        # 🧠 4. 全局大模型服务池 (LLM Clients Pool)
        # 存储实例化的 BaseLLMProvider (如 DeepSeek, Gemini)，按名称进行字典索引
        # ==========================================
        self.llm_clients: Dict[str, 'BaseLLMProvider'] = {}
        
        # 为了兼容旧版直接索取单一 client 的习惯，预留此别名 (兜底引用)
        self.llm_client: Optional['BaseLLMProvider'] = None
        
    # ==========================================
    # ⚙️ IoC 容器核心逻辑 (Service Locator 模式)
    # ==========================================
    
    def register_component(self, name: str, component: Any) -> None:
        """
        【依赖注入】向系统上下文中挂载核心服务组件 (Plugin/Component)
        :param name: 组件的全局唯一标识 (例如 "DataRecorder")
        :param component: 实例化的对象
        """
        if name in self.plugins:
            logger.warning(f"⚠️ 架构级警告: 组件 '{name}' 已经被注册，正在执行强行覆盖。请检查是否存在双重挂载。")
        
        self.plugins[name] = component
        logger.debug(f"✅ [IoC 容器] 成功挂载服务组件: {name}")

    def get_component(self, name: str) -> Optional[Any]:
        """
        【服务定位】供子探员或策略模块动态提取底层共享服务
        :param name: 需要查询的组件名称 (可以通过类名比如 'DataRecorder')
        :return: 对应的实例，若未挂载则返回 None
        """
        # 1. 精确匹配路径 key
        component = self.plugins.get(name)
        if component:
            return component
            
        # 2. 按类名匹配 (解决 registry.py 以绝对路径为 key 导致获取失败的问题)
        if hasattr(self, 'plugins') and self.plugins:
            for plugin in self.plugins.values():
                if plugin.__class__.__name__ == name:
                    return plugin

        # 【系统提示】防御性编程：不抛出 Exception，交由调用方 (如 AIAgentStrategy) 处理降级逻辑
        logger.warning(f"🚨 [IoC 容器] 寻址失败: 未找到请求的组件 '{name}'。")
        return None

    def remove_component(self, name: str) -> None:
        """
        【生命周期】从上下文中安全卸载服务，释放内存与事件总线引用
        """
        if name in self.plugins:
            del self.plugins[name]
            logger.debug(f"🗑️ [IoC 容器] 成功卸载服务组件: {name}")
        else:
            logger.debug(f"ℹ️ 尝试卸载不存在的组件 '{name}'，指令忽略。")

    def is_halted(self) -> bool:
        """检查系统是否处于熔断状态"""
        return self._is_halted

    def set_halt(self, status: bool):
        """设置熔断状态"""
        self._is_halted = status
        if status:
            logger.warning("🚨 系统全局熔断已触发！所有写操作将拦截。")
            
    @property
    def now(self) -> datetime:
        """人类视觉层时间 (自动兼容回测时钟)"""
        return self.clock.now if self.clock else datetime.now()

    @property
    def now_ts(self) -> float:
        """机器演算层时间戳 (自动兼容回测时钟)"""
        if self.clock:
            return self.clock.now.timestamp()
        return time.time()