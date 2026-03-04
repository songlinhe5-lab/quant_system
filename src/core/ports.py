"""
系统核心接口契约 (Core Ports / Interfaces)
使用 Protocol 定义鸭子类型。所有插件必须遵守这些契约，内核仅通过这些契约与外部交互。
"""
from typing import Protocol, List, Optional, Dict, Any
from datetime import datetime
from .models import StockEntity, SignalEvent, OrderEvent, FillEvent, TickEvent

# ==========================================
# 1. 基础设施契约 (Infrastructure Ports)
# ==========================================
class IClock(Protocol):
    """统一时间钟：隔离物理时间与回测时间"""
    def now(self) -> datetime:
        ...

class IPortfolio(Protocol):
    """全局记账簿：提供统一的仓位与资金视图"""
    def get_position(self, symbol: str) -> int:
        """获取某只股票的当前持仓数量"""
        ...
        
    def get_available_cash(self) -> float:
        """获取当前可用购买力"""
        ...

# ==========================================
# 2. 数据与策略契约 (Data & Strategy Ports)
# ==========================================
class IProvider(Protocol):
    """数据源适配器：屏蔽 OpenBB / Futu 的底层差异"""
    def fetch_universe(self, filters: Dict[str, Any]) -> List[str]:
        """根据条件初筛股票池，返回 Ticker 列表"""
        ...
        
    def fetch_details(self, symbols: List[str]) -> List[StockEntity]:
        """获取标的详细财务/行情快照"""
        ...

class IStrategy(Protocol):
    """传统量化策略适配器"""
    def on_tick(self, event: TickEvent) -> Optional[SignalEvent]:
        """接收到新的行情切片时触发，经过数学逻辑计算，可能返回一个买卖信号"""
        ...

# ==========================================
# 3. AI 智能体专属契约 (AI Native Ports)
# ==========================================
class ISkill(Protocol):
    """受控的原子级 AI 工具 (Skills)"""
    @property
    def name(self) -> str:
        """工具名称，供大模型识别"""
        ...
        
    @property
    def description(self) -> str:
        """工具用途与参数说明（即 Prompt 的一部分）"""
        ...
        
    def execute(self, **kwargs) -> Any:
        """大模型决定调用此工具时实际执行的沙盒逻辑"""
        ...

class IAgent(Protocol):
    """AI 决策大脑适配器"""
    def analyze(self, context_data: Dict[str, Any], available_skills: List[ISkill]) -> Optional[SignalEvent]:
        """
        AI 进行宏观解析或情绪推理的入口。
        可以将 context_data (如新闻) 喂给大模型，并允许大模型调用 available_skills。
        最终输出结构化的交易信号。
        """
        ...

# ==========================================
# 4. 风控与执行契约 (Risk & Execution Ports)
# ==========================================
class IRisk(Protocol):
    """风控网关：拥有一票否决权"""
    def check_signal(self, signal: SignalEvent, portfolio: IPortfolio) -> bool:
        """
        拦截逻辑：传入信号与当前仓位，返回 True(放行) 或 False(拦截)。
        例如：单票仓位是否超限？是否在黑名单中？
        """
        ...

class IBroker(Protocol):
    """交易执行通道：屏蔽富途实盘与本地撮合的差异"""
    def submit_order(self, order: OrderEvent) -> str:
        """提交订单，返回券商的底层 Order ID"""
        ...
        
    def cancel_order(self, order_id: str) -> bool:
        """撤销订单"""
        ...