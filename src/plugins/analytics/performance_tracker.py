import os
import time
import asyncio
import yfinance as yf
import logging
import pandas as pd
import matplotlib
matplotlib.use('Agg') # 必须在导入 pyplot 前
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec  # 🌟 引入画布布局引擎
from src.core.component import BaseComponent
from src.core.models import NotificationEvent, PortfolioSnapshotEvent

logger = logging.getLogger("PerformanceTracker")

class PerformanceTracker(BaseComponent):
    """
    盘后结算与资产可视化引擎
    💡 融合了 SQLite 历史回溯 + 双战区实盘雷达
    """
    def on_init(self) -> None:
        self.db = getattr(self.context, 'db', None)
        self.report_dir = "reports"
        self.benchmark_ticker = "^HSI" 
        os.makedirs(self.report_dir, exist_ok=True)
        self.data_points_count = 0 
        
        # 🌟 挂载一个变量，用于存储系统下线前最后一次收到的持仓快照
        self.current_positions = {}

    async def startup(self):
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        logger.info(f"📈 资产分析引擎已挂载 | 对比基准: {self.benchmark_ticker}")

    async def on_snapshot(self, event: PortfolioSnapshotEvent):
        self.data_points_count += 1
        # 🌟 核心：不仅打印，还要把最后一次的持仓缓存下来，留给关机画图用
        self.current_positions = event.positions
        logger.debug(f"📸 [ 资产快照 ] 捕获到总线数据: ${event.total_assets:,.2f} 持仓数: {len(event.positions)} 持仓: {event.positions}")

    async def shutdown(self):
        logger.info("📈 系统下线，正在执行最后的 Alpha/Beta 战绩结算...")
        
        if not self.db:
            logger.warning("⚠️ 数据库连接缺失，无法生成战报。")
            return

        try:
            # 1. 查询语句：回溯所有历史净值
            query = "SELECT timestamp, total_assets FROM account_history ORDER BY timestamp ASC"
            rows = await self.db.fetch_all(query)
            
            if not rows or len(rows) < 2:
                logger.warning("⚠️ 数据库中的历史数据点不足（需至少 2 个点），取消画图。")
                return

            # 2. 转换为 DataFrame 及其时间清洗
            df = pd.DataFrame(rows, columns=['timestamp', 'total_assets'])
            def bulletproof_parse(ts):
                try:
                    return pd.to_datetime(float(ts), unit='s')
                except ValueError:
                    return pd.to_datetime(ts, format='mixed')
            
            df['datetime'] = df['timestamp'].apply(bulletproof_parse)
            df.set_index('datetime', inplace=True)
            df.sort_index(inplace=True)
            
            # 3. 异步获取基准指数
            start_date = df.index.min().strftime('%Y-%m-%d')
            end_date = (df.index.max() + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
            df_benchmark = await asyncio.to_thread(self._fetch_benchmark, start_date, end_date)

            # 4. 🌟 异步转同步，把 DataFrame 和 持仓快照 都传给画图方法
            report_data = await asyncio.to_thread(
                self._do_dual_plot, 
                df, 
                df_benchmark, 
                self.current_positions  # 👈 传入缓存的持仓雷达
            )
            
            # 5. 向总线发射最终的图文战报
            if report_data:
                report_msg = NotificationEvent(
                    source_plugin="PerformanceTracker",
                    timestamp=self.context.now_ts,
                    msg_type="IMAGE",
                    title="📈 盘后 Alpha 双战区结算",
                    content=f"今日实盘引擎运行完毕！\n相对收益: {report_data['return']:.2f}%\n超额 Alpha: {report_data['alpha']:+.2f}%",
                    image_path=report_data['path']
                )
                self.event_bus.publish(report_msg)
                
                # 给飞书留出时间上传图片
                await asyncio.sleep(3)
            
        except Exception as e:
            logger.error(f"❌ 提取历史数据失败: {e}", exc_info=True)

    def _fetch_benchmark(self, start, end):
        """抓取基准指数"""
        try:
            ticker = yf.Ticker(self.benchmark_ticker)
            df = ticker.history(start=start, end=end, interval="5m")
            if df.empty: return pd.DataFrame()
            df.index = pd.DatetimeIndex(df.index).tz_localize(None)
            return df[['Close']]
        except Exception as e:
            logger.error(f"Benchmark fetch failed: {e}")
            return pd.DataFrame()

    def _do_dual_plot(self, df_p, df_b, current_positions: dict):
        """🌟 殿堂级 UI 重构：极致平滑 + 辉光特效 + 全英文极客布局"""
        try:
            # ==========================================
            # 🧹 1. 数据清洗与数字信号处理 (DSP)
            # ==========================================
            # A. 斩杀尖刺：使用中值滤波(Median Filter)剔除突发的脏数据Tick
            df_p['total_assets'] = df_p['total_assets'].rolling(window=5, min_periods=1, center=True).median()
            # B. 极致平滑：使用EMA(指数移动平均)让线条丝滑
            df_p['smoothed_assets'] = df_p['total_assets'].ewm(span=10, adjust=False).mean()
            
            # 计算相对收益率
            df_p['pnl_rel'] = df_p['smoothed_assets'] / df_p['smoothed_assets'].iloc[0]
            
            has_benchmark = False 
            if not df_b.empty:
                try:
                    df_b_aligned = pd.merge_asof(
                        df_p[[]], df_b[['Close']],
                        left_index=True, right_index=True,
                        direction='backward', tolerance=pd.Timedelta('12h')
                    )
                    df_b_aligned['Close'] = df_b_aligned['Close'].bfill().ffill()
                    if not df_b_aligned['Close'].isna().all():
                        first_valid_close = df_b_aligned['Close'].iloc[0]
                        # 给基准也加上微量平滑
                        df_p['bnk_rel'] = (df_b_aligned['Close'] / first_valid_close).ewm(span=5).mean()
                        has_benchmark = True
                except Exception:
                    pass

            final_pnl = (df_p['pnl_rel'].iloc[-1] - 1) * 100
            alpha = 0.0
           
            # 分拣持仓
            hk_pos = {k: v for k, v in current_positions.items() if k.startswith("HK.")}
            us_pos = {k: v for k, v in current_positions.items() if k.startswith("US.")}

            # ==========================================
            # 🎨 2. TradingView 高级调色板与画布设置
            # ==========================================
            bg_color = '#131722'       # 深空蓝灰背景
            panel_color = '#1E222D'    # 面板底色
            text_color = '#D1D4DC'     # 质感灰白
            line_color = '#2962FF'     # 机构亮蓝
            
            plt.style.use('dark_background')
            fig = plt.figure(figsize=(15, 9), dpi=150, facecolor=bg_color)
            gs = gridspec.GridSpec(2, 2, height_ratios=[2.5, 1], figure=fig, hspace=0.15, wspace=0.1)
            
            # ==========================================
            # 📈 3. 主视图：带辉光特效的资金曲线
            # ==========================================
            ax_main = fig.add_subplot(gs[0, :])
            ax_main.set_facecolor(panel_color)
            
            # 💡 辉光特效 (Glow Effect)：叠加多层不同透明度和宽度的线
            ax_main.plot(df_p.index, df_p['pnl_rel'], color=line_color, linewidth=8, alpha=0.1)
            ax_main.plot(df_p.index, df_p['pnl_rel'], color=line_color, linewidth=4, alpha=0.3)
            ax_main.plot(df_p.index, df_p['pnl_rel'], color='#6993FF', linewidth=1.5, label='QUANT EMPIRE NAV') # 核心白蓝线
            
            # 填充渐变效果区域
            ax_main.fill_between(df_p.index, df_p['pnl_rel'], df_p['pnl_rel'].min(), color=line_color, alpha=0.05)

            title_text = f"QUANT EMPIRE GLOBAL ALPHA | NAV RETURN: {final_pnl:+.2f}%"
            
            if has_benchmark and 'bnk_rel' in df_p.columns:
                ax_main.plot(df_p.index, df_p['bnk_rel'], color='#787B86', linewidth=1.2, linestyle='-.', label=f'BENCHMARK ({self.benchmark_ticker})')
                final_bnk = (df_p['bnk_rel'].iloc[-1] - 1) * 100
                alpha = final_pnl - final_bnk
                title_text += f" | ALPHA: {alpha:+.2f}%"

            # 边框与网格美化
            for spine in ax_main.spines.values(): spine.set_visible(False)
            ax_main.grid(color='#2B2F3A', linestyle='-', linewidth=0.5, alpha=0.7)
            ax_main.tick_params(colors='#787B86', labelsize=10, bottom=False, left=False)
            ax_main.set_title(title_text, color='white', fontsize=18, fontfamily='sans-serif', fontweight='bold', pad=20, loc='left')
            ax_main.legend(loc="upper left", frameon=False, fontsize=11, labelcolor=text_color)

            # ==========================================
            # 📡 4. 副视图：亚太与北美持仓雷达 (纯净文字排版)
            # ==========================================
            def draw_radar_panel(ax, title, pos_dict, accent_color):
                ax.set_facecolor(panel_color)
                ax.set_xticks([])
                ax.set_yticks([])
                for spine in ax.spines.values(): spine.set_color('#2B2F3A')
                
                # 绘制小标题
                ax.text(0.05, 0.85, title, color=accent_color, fontsize=14, fontfamily='sans-serif', fontweight='bold')
                ax.axhline(y=0.75, xmin=0.05, xmax=0.95, color='#2B2F3A', linewidth=1)
                
                # 绘制持仓列表
                y_pos = 0.60
                if not pos_dict:
                    ax.text(0.05, y_pos, "NO ACTIVE POSITIONS", color='#787B86', fontsize=12, fontfamily='monospace')
                else:
                    for sym, qty in pos_dict.items():
                        # 清爽对齐排版：[AAPL] ...... 100 SHARES
                        row_text = f"[{sym.split('.')[-1]:<5}]"
                        ax.text(0.05, y_pos, row_text, color=text_color, fontsize=12, fontfamily='monospace', fontweight='bold')
                        ax.text(0.30, y_pos, f"{qty} SHARES", color='#FFFFFF', fontsize=12, fontfamily='monospace')
                        y_pos -= 0.15

            # 亚太战区 (点缀色：朱砂红)
            ax_hk = fig.add_subplot(gs[1, 0])
            draw_radar_panel(ax_hk, "▶ APAC REGION (HKEX)", hk_pos, '#FF5252')

            # 北美战区 (点缀色：科技蓝)
            ax_us = fig.add_subplot(gs[1, 1])
            draw_radar_panel(ax_us, "▶ NA REGION (NASDAQ/NYSE)", us_pos, '#2962FF')

            # ==========================================
            # 💾 5. 输出渲染
            # ==========================================
            file_path = f"{self.report_dir}/global_alpha_{int(time.time())}.png"
            plt.savefig(file_path, facecolor=fig.get_facecolor(), bbox_inches='tight', pad_inches=0.3)
            plt.close(fig)
            
            logger.info(f"🏆 优雅战报已生成: {file_path}")
            return {
                "path": file_path,
                "return": final_pnl,
                "alpha": alpha
            }

        except Exception as e:
            logger.error(f"❌ 绘图引擎发生致命异常: {e}", exc_info=True)
            return None