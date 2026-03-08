import os
import time
import asyncio
import logging
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from typing import Any, List, Dict

from src.core.event_bus import EventBus
from src.core.models import NotificationEvent, PortfolioSnapshotEvent

logger = logging.getLogger("performance_tracker")

class PerformanceTracker:
    """盘后结算与资产可视化引擎"""
    def __init__(self, event_bus: EventBus, context):
        self.event_bus = event_bus
        self.history: List[Dict[str, Any]] = []
        
        # 确保报告目录存在
        self.report_dir = "reports"
        os.makedirs(self.report_dir, exist_ok=True)

    async def startup(self):
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        logger.info("📈 资产可视化引擎已挂载，正在静默采集净值数据...")

    async def on_snapshot(self, event: PortfolioSnapshotEvent):
        """记录每次快照，供盘后使用"""
        self.history.append({
            "timestamp": event.timestamp,
            "total_assets": event.total_assets,
            "cash": event.cash,
            "positions_value": event.positions_value
        })
        # 🌟 加这一行显影日志：
        logger.debug(f"📸 [ 资产快照 ] 成功采集当前净值: ${event.total_assets:,.2f} | 累计数据点: {len(self.history)}")

    async def shutdown(self):
        logger.info("📈 系统正在退出，开始生成盘后资金曲线分析报告...")
        if len(self.history) < 2:
            logger.warning("⚠️ 采集到的数据点不足以绘制资金曲线。")
            return
            
        # 🌟 核心：将画图这件极其阻塞主线程的事情，扔进独立线程池执行！
        await asyncio.to_thread(self._generate_report)

    def _generate_report(self):
        """完全同步的方法，运行在子线程，专心处理数据和画图"""
        try:
            df = pd.DataFrame(self.history)
            df['datetime'] = pd.to_datetime(df['timestamp'])
            df.set_index('datetime', inplace=True)
            
            # 1. 计算核心指标
            initial_asset = df['total_assets'].iloc[0]
            final_asset = df['total_assets'].iloc[-1]
            total_return = (final_asset - initial_asset) / initial_asset
            
            # 计算最大回撤 (Max Drawdown)
            rolling_max = df['total_assets'].cummax()
            drawdown = (df['total_assets'] - rolling_max) / rolling_max
            max_drawdown = drawdown.min()
            
            # 2. 绘制极客风/暗黑系图表
            plt.style.use('dark_background')
            fig, ax = plt.subplots(figsize=(12, 6), dpi=120)
            
            ax.plot(df.index, df['total_assets'], color='#00ffcc', linewidth=2, label='Total Assets')
            ax.fill_between(df.index, df['total_assets'], alpha=0.1, color='#00ffcc')
            
            # 美化图表
            ax.set_title(f"Quant System Performance (Return: {total_return*100:.2f}% | MDD: {max_drawdown*100:.2f}%)", 
                         fontsize=14, color='white', pad=20)
            ax.set_ylabel("Net Asset Value ($)", color='white')
            ax.grid(color='#333333', linestyle='--', linewidth=0.5)
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.legend(loc="upper left")
            
            # 保存图片
            file_name = f"{self.report_dir}/equity_curve_{int(time.time())}.png"
            plt.tight_layout()
            plt.savefig(file_name, facecolor='#111111')
            plt.close()
            
            logger.info(f"📊 [ 战报生成 ] 资金曲线图已成功保存至: {file_name}")
            logger.info(f"🏆 [ 战绩结算 ] 总收益率: {total_return*100:.3f}% | 最大回撤: {max_drawdown*100:.3f}%")
            
            # 🌟 新增：通过跨线程安全投递，呼叫移动端网关
            msg_content = (
                f"### 📈 盘后结算战报\n"
                f"- **总收益率**: {total_return*100:.3f}%\n"
                f"- **最大回撤**: {max_drawdown*100:.3f}%\n"
                f"- **曲线图存档**: `{file_name}`\n"
                f"> *Quant System Out.*"
            )
            
            notice_event = NotificationEvent(
                event_id=f"MSG_{int(time.time())}",
                source_plugin="PerformanceTracker",
                msg_type="markdown",
                title="📈 盘后资金曲线分析",
                content=msg_content
            )
            self.event_bus.publish_threadsafe(notice_event)
            
        except Exception as e:
            logger.error(f"❌ 画图引擎崩溃: {str(e)}", exc_info=True)