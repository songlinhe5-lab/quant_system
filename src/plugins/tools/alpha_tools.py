import logging
from websockets import asyncio
import yfinance as yf
from typing import Dict, Any
import asyncio

# 假设 BaseTool 在核心工具模块中，若路径不同请根据实际项目结构微调
from src.plugins.clients.futu.futu_client import FutuClient
from src.core.agentic_tools import BaseTool
from futu import RET_OK

logger = logging.getLogger("AlphaTools")

class ShortSqueezeScannerTool(BaseTool):
    """
    🩳 散户逼空扫描仪 (Short Squeeze Scanner)
    作用：探测标的的做空比例 (Short Interest) 与回补天数 (Days to Cover)。
    使用场景：当标的出现无基本面支撑的巨量暴涨时，验证是否为空头踩踏逼空。
    """
    
    @property
    def name(self) -> str:
        """工具的唯一标识符"""
        return "get_short_squeeze_metrics"
    
    @property
    def description(self) -> str:
        """工具描述，大模型强依赖此描述决定调用时机"""
        return "获取股票的做空数据指标（做空比例、回补天数）。当发现成交量异常激增但缺乏利好新闻时，使用此工具判断是否发生了做空踩踏（逼空/Short Squeeze）。"
    
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        """满足 Function Calling 标准的 JSON Schema"""
        return {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "股票代码，例如 'AAPL', 'NVDA', 'TSLA'"
                }
            },
            "required": ["symbol"]
        }

    def __init__(self):
        # 内部缓存已移除，交由统一的 ToolRegistry 全局缓存池进行管理与兜底
        pass

    async def execute(self, symbol: str, **kwargs) -> str:
        """
        执行物理提取逻辑，向 yfinance 索取做空数据。
        注：异常处理已交由外层的 ToolRegistry 统一拦截并触发历史缓存兜底。
        """
        # 统一格式化 ticker
        clean_symbol = symbol.replace("US.", "").replace("HK.", "")
        if clean_symbol.isdigit():
            clean_symbol = f"{clean_symbol}.HK"

        logger.info(f"🔍 [Tool] 发起网络请求提取做空指标: {clean_symbol}")
        
        # 这里的异常会向上抛出，触发 ToolRegistry 的“防线 3：老缓存续命”
        ticker = yf.Ticker(clean_symbol)
        info = ticker.info
        
        # 提取核心逼空因子
        short_pct_float = info.get('shortPercentOfFloat', 0.0)
        short_ratio = info.get('shortRatio', 0.0) # Days to cover
        shares_short = info.get('sharesShort', 0)
        
        # 数据清洗与格式化
        short_pct_str = f"{short_pct_float * 100:.2f}%" if short_pct_float else "未知"
        
        # 构建诊断报告供大模型阅读
        report = f"【{clean_symbol} 做空结构与逼空诊断报告】\n"
        report += f"- 占流通股做空比例 (Short % of Float): {short_pct_str}\n"
        report += f"- 空头回补天数 (Days to Cover / Short Ratio): {short_ratio} 天\n"
        report += f"- 绝对做空股数: {shares_short:,} 股\n"
        
        # 智能体指导建议 (辅助 AI 推理)
        report += "\n💡 [诊断建议]: "
        if short_pct_float and short_pct_float > 0.15 and short_ratio > 3:
            report += "做空比例超过 15% 且回补天数大于 3 天。如果当前伴随成交量激增和价格上涨，极大概率正在发生典型的 **空头踩踏逼空 (Short Squeeze)**。建议顺势做多（BUY）。"
        elif short_pct_float and short_pct_float < 0.05:
            report += "做空比例极低 (<5%)。当前的上涨属于真实的买盘驱动，非空头平仓所致。"
        else:
            report += "做空数据处于正常水平，无明显的逼空 (Short Squeeze) 风险或机会。"
            
        return report
    

class OrderBookImbalanceTool(BaseTool):
    """
    ⚖️ 盘口失衡探测器 (Order Book Imbalance Tool)
    作用：探测标的 LV2 订单簿中的十档买卖盘分布，计算压单与托单的资金失衡率。
    使用场景：当 AI 发现 RSI 极度超卖准备抄底时，扫描上方是否存在天量卖单压盘（诱多陷阱）。
    """
    
    @property
    def name(self) -> str:
        return "get_order_book_imbalance"
    
    @property
    def description(self) -> str:
        return "获取股票实时的 LV2 十档买卖盘数据，分析多空挂单的资金失衡情况。当准备抄底或追高时，调用此工具扫描是否存在天量压盘或托单，以防范流动性陷阱和滑点摩擦。"
    
    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "股票代码，例如 'US.AAPL', 'HK.00700'"
                }
            },
            "required": ["symbol"]
        }

    def __init__(self):
        # 直接获取富途单例门面，无需重复配置
        self.futu_client = FutuClient()

    async def execute(self, symbol: str, **kwargs) -> str:
        """
        执行物理提取逻辑，向富途索取 LV2 订单簿。
        """
        logger.info(f"🔍 [Tool] 发起网络请求提取 LV2 盘口深度: {symbol}")
        
        # 🌟 核心修复：直接通过门面判断状态，杜绝内部实现泄漏
        if not getattr(self.futu_client, 'is_connected', False):
            return f"⚠️ [系统警报]: 富途底层物理通道未连接，无法获取 {symbol} 的微观盘口数据。建议降低交易置信度或暂缓建仓。"

        try:
            # 🌟 核心物理调用：利用 to_thread 防止阻塞主循环，调用门面的代理方法获取 10 档盘口
            ret, data = await asyncio.to_thread(
                self.futu_client.get_order_book, symbol, num=10
            )
            
            if ret != RET_OK:
                return f"⚠️ 盘口获取失败: {data}"
                
            # 解析富途返回的字典数据 (包含 Bid 和 Ask 列表)
            ask_list = data.get('Ask', [])
            bid_list = data.get('Bid', [])
            
            total_ask_volume = sum([item[1] for item in ask_list]) # 卖单总股数
            total_bid_volume = sum([item[1] for item in bid_list]) # 买单总股数
            
            if total_ask_volume == 0 and total_bid_volume == 0:
                return f"⚠️ {symbol} 当前盘口无流动性挂单，可能处于非交易时段或停牌。"

            # 🌟 计算盘口失衡率 (Imbalance Ratio)
            # 范围 [-1, 1]。 1 代表全是卖单(极度看空)，-1 代表全是买单(极度看多)
            total_volume = total_ask_volume + total_bid_volume
            imbalance_ratio = (total_ask_volume - total_bid_volume) / total_volume

            # 构建大模型诊断报告
            report = f"【{symbol} 微观交易结构与 LV2 盘口诊断】\n"
            report += f"- 十档卖盘总压单 (Ask Volume): {total_ask_volume:,} 股\n"
            report += f"- 十档买盘总托单 (Bid Volume): {total_bid_volume:,} 股\n"
            report += f"- 资金失衡率 (Imbalance Ratio): {imbalance_ratio:+.2f} (区间[-1, 1])\n"
            
            # 智能体指导建议
            report += "\n💡 [指令与建议]: "
            if imbalance_ratio > 0.6:
                report += "🔴 上方存在 **天量卖单压盘**（失衡率极高）。若技术面提示超卖，大概率为『诱多接飞刀』陷阱。强烈建议【取消买入】或【推迟建仓】。"
            elif imbalance_ratio < -0.6:
                report += "🟢 下方存在 **巨量买单托盘**。资金承接力极强，若正在执行突破追多策略，此盘口结构提供了强有力的安全垫，建议【确认买入】。"
            else:
                report += "⚪ 盘口多空力量相对均衡，无明显的微观结构操控迹象。请继续依赖宏观和技术面指标做出决策。"
                
            return report

        except Exception as e:
            logger.error(f"💥 [Tool] 获取盘口数据崩溃: {e}")
            return f"⚠️ 盘口探测器发生异常，无法提供微观结构参考。"