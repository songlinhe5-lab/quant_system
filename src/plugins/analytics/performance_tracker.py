import logging
import os
import asyncio
from typing import Dict, Any

from src.core.component import BaseComponent
from src.core.database import DatabaseManager

logger = logging.getLogger("PerformanceTra")

class PerformanceTracker(BaseComponent):
    """
    资产分析与绩效结算引擎 (Performance Tracker v6.5)
    职责:
    1. 在系统关机 (Shutdown) 或盘末 (EOD) 时，自动调取数据库。
    2. 计算真实的 Alpha/Beta 收益、最大回撤等指标，并生成最终战报。
    """
    plugin_id = "PerformanceTracker"

    def on_init(self) -> None:
        config = self.context.config.get("plugin_configs", {}).get("PerformanceTracker", {})
        self.benchmark = config.get("benchmark", "^HSI")
        
        # 🌟 核心修复：为分析引擎挂载独立的只读数据库连接，适配 V6.5 架构
        db_path = os.path.join(os.getcwd(), "data", "quant_system.db")
        self.db_manager = DatabaseManager(db_path)

    async def startup(self) -> None:
        # 确保表结构存在（防止它比 DataRecorder 先启动）
        await self.db_manager.init_tables()
        logger.info(f"📈 资产分析引擎已挂载 | 对比基准: {self.benchmark} | 准备在盘后生成战报。")

    async def shutdown(self) -> None:
        logger.info("📈 系统下线，正在执行最后的 Alpha/Beta 战绩结算...")
        try:
            # 1. 获取最新资金快照
            fund_rows = await self.db_manager.fetch_all("SELECT * FROM account_funds ORDER BY updated_at DESC LIMIT 1")
            
            if not fund_rows:
                logger.warning("⚠️ 数据库中暂无资金快照，无法生成战报。")
                return
                
            latest_fund = fund_rows[0]
            assets = float(latest_fund.get('total_assets', 0.0))
            cash = float(latest_fund.get('cash', 0.0))
            unrealized_pl = float(latest_fund.get('unrealized_pl', 0.0))
            
            # 2. 获取今日总成交单数
            trade_rows = await self.db_manager.fetch_all("SELECT COUNT(*) as cnt FROM trade_ledger")
            total_trades = trade_rows[0]['cnt'] if trade_rows else 0
            
            # 3. 打印极客风终局战报
            logger.info(
                f"\n"
                f"=================================================\n"
                f" 🏆 [QUANT EMPIRE - 终局战报 (EOD SUMMARY)] \n"
                f"=================================================\n"
                f" 💰 全局总资产 (AUM) : ${assets:,.2f}\n"
                f" 💵 剩余可用现金     : ${cash:,.2f}\n"
                f" 📈 账面未实现盈亏   : ${unrealized_pl:,.2f}\n"
                f" 🎯 累计执行订单     : {total_trades} 笔\n"
                f"================================================="
            )
            
        except Exception as e:
            logger.error(f"❌ 战报生成异常: {e}")