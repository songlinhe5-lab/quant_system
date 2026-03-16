import logging
import asyncio
from datetime import datetime, timezone, timedelta

from src.core.component import BaseComponent
from src.plugins.domain_events import CashFlowSyncRequestEvent, EODSyncRequestEvent

logger = logging.getLogger("SettlementEngine")

class SettlementEngine(BaseComponent):
    """
    统一清算与对账中心 (Settlement & Reconciliation Engine)
    定位: 系统的中后台 (Middle/Back Office)。
    职责: 
    1. 负责每日的盘末绝对对账 (EOD Sync)。
    2. 🌟 负责每日盘后拉取绝对现金流水 (CashFlow Sync) 以便计算真实 TWRR 收益率。
    """
    plugin_id = "SettlementEngine"

    def on_init(self) -> None:
        self.is_running = False
        self._eod_cron_task = None

    async def startup(self) -> None:
        self.is_running = True
        logger.info("🧾 财务大管家 (Settlement Engine) 已就绪，接管全局资金对账与清算任务。")
        
        if not self._eod_cron_task or self._eod_cron_task.done():
            self._eod_cron_task = asyncio.create_task(self._eod_sync_cron_loop())

    async def shutdown(self) -> None:
        self.is_running = False
        if self._eod_cron_task and not self._eod_cron_task.done():
            self._eod_cron_task.cancel()
        logger.info("🧾 财务大管家安全下线。")

    # ==========================================
    # 🧹 盘末绝对对账守护 (EOD Reconciliation)
    # ==========================================
    async def _eod_sync_cron_loop(self):
        """每日盘末自动触发资金与持仓的绝对审计，彻底消除系统运行漂移"""
        logger.info("🕒 [EOD 守护] 盘末自动对账与审计巡逻已启动...")
        hk_synced_today = False
        us_synced_today = False
        
        while self.is_running:
            try:
                # 统一使用北京时间(东八区)作为判定基准
                tz_utc_8 = timezone(timedelta(hours=8))
                now = datetime.now(tz_utc_8)
                hm = now.hour * 100 + now.minute
                clearing_date_str = now.strftime('%Y-%m-%d')
                
                # 每天中午 12:00 准时重置当天的对账标志位
                if hm == 1200:
                    hk_synced_today = False
                    us_synced_today = False
                
                # 周末休市不产生漂移，无需审计，直接深度休眠
                if now.weekday() >= 5:
                    await asyncio.sleep(3600)
                    continue
                    
                # 🇭🇰 港股对账：北京时间 16:30 (港股 16:00 收市，留出半小时让底层数据结算)
                if hm == 1630 and not hk_synced_today:
                    logger.warning("🧹 [EOD 审计] 触发港股 (HK) 盘末绝对对账，强制清扫内存账本漂移！")
                    self.event_bus.publish(EODSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="HK"
                    ))
                    # 🌟 同步拉取当日现金流水
                    self.event_bus.publish(CashFlowSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="HK", clearing_date=clearing_date_str
                    ))
                    hk_synced_today = True
                    
                # 🇺🇸 美股对账：北京时间 06:00 (美股常规交易最晚到北京时间 05:00，设在 06:00 完美避开所有夏冬令时延后)
                if hm == 600 and not us_synced_today:
                    logger.warning("🧹 [EOD 审计] 触发美股 (US) 盘末绝对对账，强制清扫内存账本漂移！")
                    self.event_bus.publish(EODSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="US"
                    ))
                    # 🌟 同步拉取当日现金流水 (美股结算日期使用北京时间的当天日期亦可，富途底层支持宽泛查询)
                    self.event_bus.publish(CashFlowSyncRequestEvent(
                        timestamp=self.context.now_ts, source_plugin=self.plugin_id, market="US", clearing_date=clearing_date_str
                    ))
                    us_synced_today = True
                    
            except Exception as e:
                logger.error(f"❌ EOD 定时器检查异常: {e}")
                
            # 每 30 秒巡逻一次
            await asyncio.sleep(30)