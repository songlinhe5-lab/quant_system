import os
import time
import asyncio
import yfinance as yf
import logging
import pandas as pd
import matplotlib
matplotlib.use('Agg') # 必须在导入 pyplot 前
import matplotlib.pyplot as plt
from src.core.component import BaseComponent
from src.core.models import NotificationEvent, PortfolioSnapshotEvent

logger = logging.getLogger("performance_tracker")

class PerformanceTracker(BaseComponent):
    """
    盘后结算与资产可视化引擎
    💡 改造逻辑：不再自建内存缓存，关闭时统一从数据库回溯全量历史。
    """
    def on_init(self) -> None:
        # 从上下文获取数据库连接
        self.db = getattr(self.context, 'db', None)
        self.report_dir = "reports"
        self.benchmark_ticker = "^HSI" # 默认对比恒生指数
        os.makedirs(self.report_dir, exist_ok=True)
        self.data_points_count = 0 

    async def startup(self):
        # 仍然订阅快照，但仅用于在日志里跳个计数，给人心理安慰
        self.event_bus.subscribe(PortfolioSnapshotEvent, self.on_snapshot)
        logger.info(f"📈 资产分析引擎已挂载 | 对比基准: {self.benchmark_ticker}")

    async def on_snapshot(self, event: PortfolioSnapshotEvent):
        self.data_points_count += 1
        # 仅打印 debug 日志，不占用内存存列表
        logger.debug(f"📸 [ 资产快照 ] 捕获到总线数据: ${event.total_assets:,.2f}")

    async def shutdown(self):
        logger.info("📈 系统下线，正在执行最后的 Alpha/Beta 战绩结算...")
        
        # 1. 从 SQLite 读取全量历史（包含以前运行的数据）
        if not self.db:
            logger.warning("⚠️ 数据库连接缺失，无法生成战报。")
            return

        try:
            # 查询语句：回溯所有历史净值
            query = "SELECT timestamp, total_assets FROM account_history ORDER BY timestamp ASC"
            rows = await self.db.fetch_all(query)
            
            # 3. 结果校验
            if not rows or len(rows) < 2:
                logger.warning("⚠️ 数据库中的历史数据点不足（需至少 2 个点），取消画图。")
                return

            # 2. 转换为 DataFrame
            df = pd.DataFrame(rows, columns=['timestamp', 'total_assets'])
            # 🚨 替换这里 👇
            # 定义一个能通杀 Float、标准字符串、带微秒字符串的解析函数
            def bulletproof_parse(ts):
                try:
                    # 先尝试当作新版 float (Unix Timestamp) 解析
                    return pd.to_datetime(float(ts), unit='s')
                except ValueError:
                    # 如果抛出 ValueError，说明是历史遗留字符串，交由 mixed 模式自动推断
                    return pd.to_datetime(ts, format='mixed')
            df['datetime'] = df['timestamp'].apply(bulletproof_parse)
            # 兼容处理：数据库里可能是 float 时间戳，也可能是字符串
            # df['datetime'] = pd.to_datetime(df['timestamp'], unit='s' if isinstance(rows[0][0], (int, float)) else None)
            df.set_index('datetime', inplace=True)
            df.sort_index(inplace=True)
            
            # 2. 获取对应的基准指数数据 (异步调用线程池)
            start_date = df.index.min().strftime('%Y-%m-%d')
            end_date = (df.index.max() + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
            
            df_benchmark = await asyncio.to_thread(self._fetch_benchmark, start_date, end_date)

            # 3. 异步转同步线程池执行画图，防止阻塞关闭序列
            report_data = await asyncio.to_thread(self._do_dual_plot, df, df_benchmark)
            
            # 🌟 回到主协程的安全环境，向总线开火！
            if report_data:
                report_msg = NotificationEvent(
                    event_id=f"REPORT_{int(time.time())}",
                    source_plugin="PerformanceTracker",
                    msg_type="IMAGE",
                    title="📈 盘后 Alpha 结算战报",
                    content=f"今日实盘引擎运行完毕！\n相对收益: {report_data['return']:.2f}%\n超额 Alpha: {report_data['alpha']:+.2f}%",
                    image_path=report_data['path']
                )
                self.event_bus.publish(report_msg)
                
                # 🛡️ 终极续命术：强制休眠 3 秒！
                # 留出足够的时间让 NotificationProvider 完成“图片上传 -> 拿回Key -> 推送Webhook”的全套网络 IO
                await asyncio.sleep(3)
            
        except Exception as e:
            logger.error(f"❌ 提取历史数据失败: {e}", exc_info=True)
            
            

    def _generate_report(self, df: pd.DataFrame):
        """运行在独立线程：专业绘图逻辑"""
        try:
            # 计算指标
            initial_asset = df['total_assets'].iloc[0]
            final_asset = df['total_assets'].iloc[-1]
            total_return = (final_asset - initial_asset) / initial_asset
            
            rolling_max = df['total_assets'].cummax()
            drawdown = (df['total_assets'] - rolling_max) / rolling_max
            max_drawdown = drawdown.min()

            # 绘图 
            plt.style.use('dark_background')
            fig, ax = plt.subplots(figsize=(12, 7), dpi=120)
            
            # 主曲线
            ax.plot(df.index, df['total_assets'], color='#00ffcc', linewidth=1.5, label='Equity Curve')
            ax.fill_between(df.index, df['total_assets'], initial_asset, 
                            where=(df['total_assets'] >= initial_asset), color='#00ffcc', alpha=0.1)
            ax.fill_between(df.index, df['total_assets'], initial_asset, 
                            where=(df['total_assets'] < initial_asset), color='#ff3333', alpha=0.1)

            # 装饰
            ax.set_title(f"Quant Empire Performance\nReturn: {total_return*100:.2f}% | MDD: {max_drawdown*100:.2f}%", 
                         fontsize=12, color='white', pad=20)
            ax.grid(color='#333333', linestyle='--', alpha=0.5)
            ax.legend(loc="upper left")
            
            # 保存
            file_name = f"{self.report_dir}/report_{int(time.time())}.png"
            plt.tight_layout()
            plt.savefig(file_name, facecolor='#111111')
            plt.close()
            
            logger.info(f"🏆 [ 战报生成 ] 历史全量曲线已保存: {file_name}")
            
            # 跨线程安全发送通知
            msg = (f"### 📈 策略运行结算\n- **总收益**: {total_return*100:.3f}%\n"
                   f"- **最大回撤**: {max_drawdown*100:.3f}%\n- **数据点**: {len(df)} pts")
            
            notice = NotificationEvent(
                event_id=f"MSG_{int(time.time())}",
                source_plugin="PerformanceTracker",
                msg_type="markdown",
                title="📈 历史净值分析报告",
                content=msg
            )
            self.event_bus.publish_threadsafe(notice)

        except Exception as e:
            logger.error(f"❌ 画图引擎内部异常: {e}")
            
    def _fetch_benchmark(self, start, end):
        """抓取基准指数"""
        try:
            ticker = yf.Ticker(self.benchmark_ticker)
            # 抓取 5 分钟频率以便精准对齐（如果数据跨度大可改用 1d）
            df = ticker.history(start=start, end=end, interval="5m")
            
            if df.empty:
                return pd.DataFrame()
                
            # 🚨 核心修复：强行剥离时区信息 (tz-naive)
            # yfinance 返回的 index 可能是带时区的 DatetimeIndex
            df.index = pd.DatetimeIndex(df.index).tz_localize(None)
            
            return df[['Close']]
        except Exception as e:
            logger.error(f"抓取基准数据失败: {e}")
            return pd.DataFrame()

    def _do_dual_plot(self, df_p, df_b):
        """在独立线程中绘制双曲线对比图"""
        try:
            # --- 核心算法：归一化 (Normalize to 1.0) ---
            # --- 1. 计算自身相对收益 (Normalize to 1.0) ---
            df_p['pnl_rel'] = df_p['total_assets'] / df_p['total_assets'].iloc[0]
            
            has_benchmark = False # 默认没有基准
            
            # --- 2. 尝试对齐基准数据 ---
            if not df_b.empty:
                try:
                    # 🚨 保护性对齐：使用 asof 进行就近匹配，而不是强制强行 reindex
                    # 这能完美解决频率不一致的问题（比如账本是乱序的秒级，指数是整点的5分钟级）
                    df_b_aligned = pd.merge_asof(
                        df_p[[]], # 取左表（账本）的时间轴
                        df_b[['Close']], # 取右表（指数）的数据
                        left_index=True, right_index=True,
                        direction='backward', # 向后找最近的一个指数收盘价
                        tolerance=pd.Timedelta('12h')
                    )
                    
                    # 如果开头有空值（比如大盘还没开盘你系统先开了），用第一个有效值填充
                    df_b_aligned['Close'] = df_b_aligned['Close'].bfill().ffill()
                    
                    # 只有当 Close 列真的有数据时才进行计算
                    if not df_b_aligned['Close'].isna().all():
                        first_valid_close = df_b_aligned['Close'].iloc[0]
                        # 注入到 df_p 中
                        df_p['bnk_rel'] = df_b_aligned['Close'] / first_valid_close
                        has_benchmark = True
                    else:
                        logger.warning("⚠️ 基准数据对齐后全为空值，降级为单曲线绘制。")
                except Exception as e:
                    logger.warning(f"⚠️ 基准数据对齐失败 ({e})，降级为单曲线绘制。")

            # --- 绘图逻辑 ---
            plt.style.use('dark_background')
            fig, ax = plt.subplots(figsize=(12, 6), dpi=130)
            
            # 绘制账户曲线
            ax.plot(df_p.index, df_p['pnl_rel'], color='#00ffcc', linewidth=2, label='My AI Strategy')
            
            alpha = 0.0
            final_pnl = (df_p['pnl_rel'].iloc[-1] - 1) * 100

            if has_benchmark and 'bnk_rel' in df_p.columns:
                # 绘制基准曲线
                ax.plot(df_p.index, df_p['bnk_rel'], color='#aaaaaa', linestyle='--', alpha=0.6, label=f'Benchmark ({self.benchmark_ticker})')
                
                # 计算 Alpha
                final_bnk = (df_p['bnk_rel'].iloc[-1] - 1) * 100
                alpha = final_pnl - final_bnk

                # 填充 Alpha 区域
                ax.fill_between(df_p.index, df_p['pnl_rel'], df_p['bnk_rel'], 
                                where=(df_p['pnl_rel'] >= df_p['bnk_rel']), color='green', alpha=0.1)
                ax.fill_between(df_p.index, df_p['pnl_rel'], df_p['bnk_rel'], 
                                where=(df_p['pnl_rel'] < df_p['bnk_rel']), color='red', alpha=0.1)

            # 美化
            title_text = f"Performance vs Benchmark\nReturn: {final_pnl:.2f}%"
            if has_benchmark:
                title_text += f" | Alpha: {alpha:+.2f}%"
                
            ax.set_title(title_text, color='white', fontsize=14, pad=20)
            ax.set_ylabel("Relative Growth (Starting at 1.0)")
            ax.grid(color='#333333', linestyle=':', alpha=0.5)
            ax.legend(loc="upper left")

            file_path = f"{self.report_dir}/alpha_report_{int(time.time())}.png"
            plt.tight_layout()
            plt.savefig(file_path, facecolor='#111111')
            plt.close()
            
            logger.info(f"🏆 战报已生成: {file_path} | Alpha: {alpha:+.2f}%")
            
            return {
                "path": file_path,
                "return": final_pnl,
                "alpha": alpha
            }
            
            # # 🌟 新增：挂载图片路径，通过总线呼叫通信兵
            # report_msg = NotificationEvent(
            #     event_id=f"REPORT_{int(time.time())}",
            #     source_plugin="PerformanceTracker",
            #     msg_type="IMAGE",
            #     title="📈 盘后战报 (Alpha 结算)",
            #     content=f"今日资产运行完毕！\n相对收益: {final_pnl:.2f}%\n超额 Alpha: {alpha:+.2f}%",
            #     image_path=file_path
            # )
            # # 因为这里在独立线程运行，需确保投递回主线程的事件循环
            # loop = asyncio.get_running_loop()
            # loop.call_soon_threadsafe(self.event_bus.publish, report_msg)

        except Exception as e:
            logger.error(f"❌ 绘图引擎发生致命异常: {e}", exc_info=True)
            return None