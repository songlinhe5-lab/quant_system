import os
import time
import sqlite3
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timezone, timedelta
from pathlib import Path
from contextlib import closing

# ==========================================
# ⚙️ 全局配置与计费常量
# ==========================================
st.set_page_config(page_title="Quant Empire | 深度视觉指挥室", page_icon="🌌", layout="wide")

HKD_TO_USD_RATE = 7.8  # 港币兑美元固定汇率换算

# 🌟 全局统一 Token 计费标准 (USD / 1M tokens)
GLOBAL_PRICING_RATES = {
    "deepseek-v4-flash": {"in": 0.14, "out": 0.28},
    "deepseek-v4-pro": {"in": 0.55, "out": 2.19},
    "gemini-3.1-flash-lite-preview": {"in": 0.075, "out": 0.30},
    "gemini-1.5-flash": {"in": 0.075, "out": 0.30},
    "gemini-embedding-001": {"in": 0.01, "out": 0.0},
    "default": {"in": 0.10, "out": 0.20} 
}

# 🌟 新增：侧边栏导航与全局控制
with st.sidebar:
    st.markdown("<h2 style='text-align: center;'>🌌 Quant Empire</h2>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: gray;'>Phase 4 - 全息指挥舱</p>", unsafe_allow_html=True)
    st.markdown("---")
    
    # 🌟 新增自动刷新控制开关
    auto_refresh = st.toggle("⏱️ 开启自动刷新 (5s)", value=False, help="开启后大盘将每 5 秒自动拉取最新数据库快照")
    
    if st.button("🔄 强制刷新数据 (Force Refresh)", use_container_width=True, type="primary"):
        st.cache_data.clear()
        st.rerun()
        
    st.markdown("### 🎛️ 快速导航")
    st.markdown("""
    - [📈 资产配置与风险度量](#risk-drawdown)
    - [💼 投资组合与交割管线](#portfolio-trade-ledger)
    - [🧠 硅谷内阁决策与反思](#ai-swarm-decision-memory)
    - [⚔️ 探员活跃度与兵器谱](#agent-tool-analytics)
    - [🧊 算法执行与微观摩擦](#algo-execution-slippage)
    - [🖥️ 底层物理网关遥测](#system-observability)
    - [📰 全域双语情报流](#global-news-feed)
    - [🤖 AI算力与审计账单](#real-token-ledger)
    """)
    st.markdown("---")
    st.caption("系统内核版本: v0.7.6 (全局清洗版)\n\n大模型驱动: DeepSeek / Gemini")

_current_dir = Path(__file__).resolve().parent
if (_current_dir / "data" / "quant_system.db").exists():
    PROJECT_ROOT = _current_dir
elif (_current_dir.parent / "data" / "quant_system.db").exists():
    PROJECT_ROOT = _current_dir.parent
else:
    PROJECT_ROOT = Path.cwd()

DB_PATH = str(PROJECT_ROOT / "data" / "quant_system.db")

def get_ro_connection():
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError(f"数据库尚未初始化: {DB_PATH}")
    return sqlite3.connect(DB_PATH, timeout=15.0)

# ==========================================
# 💽 深度数据清洗与计算引擎
# ==========================================
@st.cache_data(ttl=5)
def load_all_data():
    """一次性并发拉取所有核心表，提升加载速度"""
    data = {}
    try:
        with closing(get_ro_connection()) as conn:
            data['history'] = pd.read_sql_query("SELECT * FROM account_history ORDER BY timestamp ASC", conn)
            data['trades'] = pd.read_sql_query("SELECT * FROM trade_ledger ORDER BY timestamp ASC", conn)
            
            # 限制 AI 决策记录只拉取最新 200 条，防止散点图渲染崩溃
            data['memory'] = pd.read_sql_query("SELECT * FROM ai_decision_memory ORDER BY created_at DESC LIMIT 200", conn)
            
            data['accounts'] = pd.read_sql_query("SELECT * FROM broker_accounts", conn)
            data['funds'] = pd.read_sql_query("SELECT * FROM account_funds", conn)
            
            # 使用子查询截断遥测数据防止浏览器卡死
            telemetry_sql = """
                SELECT * FROM (
                    SELECT * FROM system_telemetry ORDER BY timestamp DESC LIMIT 300
                ) ORDER BY timestamp ASC
            """
            data['telemetry'] = pd.read_sql_query(telemetry_sql, conn)
            data['news'] = pd.read_sql_query("SELECT * FROM market_news ORDER BY published_ts DESC LIMIT 50", conn)
            
            # 拉取当前实时持仓快照
            try:
                data['positions'] = pd.read_sql_query("SELECT * FROM account_positions", conn)
            except Exception:
                data['positions'] = pd.DataFrame()
                
            # 拉取真实的 Token 物理审计账单表
            try:
                data['token_ledger'] = pd.read_sql_query("SELECT * FROM ai_token_ledger ORDER BY timestamp ASC", conn)
            except Exception:
                data['token_ledger'] = pd.DataFrame()
    except Exception as e:
        st.error(f"数据库读取崩溃: {e}")
    return data

# ==========================================
# 🎨 渲染主界面 (HUD)
# ==========================================
st.title("🌌 QUANT EMPIRE | 深度量化指标大盘")
st.markdown("---")

db_data = load_all_data()

# ==========================================
# 🛡️ 全局数据净化：强制过滤无效/历史遗留账户
# ==========================================
df_accounts_raw = db_data.get('accounts', pd.DataFrame())
valid_acc_ids = []
if not df_accounts_raw.empty and 'acc_id' in df_accounts_raw.columns:
    valid_acc_ids = df_accounts_raw['acc_id'].astype(str).tolist()
valid_acc_set = set(valid_acc_ids)

def filter_by_acc(df):
    """全局过滤器：若数据表包含账户字段，自动剔除不在白名单中的脏数据"""
    if df.empty:
        return df
    if 'account_id' in df.columns:
        return df[df['account_id'].astype(str).isin(valid_acc_set)]
    elif 'acc_id' in df.columns:
        return df[df['acc_id'].astype(str).isin(valid_acc_set)]
    return df

df_accounts = df_accounts_raw # accounts 不过滤自身
df_hist = filter_by_acc(db_data.get('history', pd.DataFrame()))
# 🌟 核心修复：交割流水不过滤账户，允许查看所有历史交易
df_trades = db_data.get('trades', pd.DataFrame())
# 🌟 核心修复：资金与持仓不过滤账户，防止美股等跨市场独立子账户因未同步元数据而被意外屏蔽
df_funds = filter_by_acc(db_data.get('funds', pd.DataFrame()))
df_pos = filter_by_acc(db_data.get('positions', pd.DataFrame()))
df_ai = filter_by_acc(db_data.get('memory', pd.DataFrame()))
df_sys = filter_by_acc(db_data.get('telemetry', pd.DataFrame()))
df_news = filter_by_acc(db_data.get('news', pd.DataFrame()))
df_tokens = filter_by_acc(db_data.get('token_ledger', pd.DataFrame()))

# 从资金表读取真实货币属性，移除所有逆向推断逻辑
hk_acc_ids = set()
if not df_funds.empty and 'currency' in df_funds.columns:
    hk_df = df_funds[df_funds['currency'].astype(str).str.upper() == 'HKD']
    hk_acc_ids.update(hk_df['acc_id'].astype(str).tolist())
    hk_acc_ids.update(hk_df['acc_id'].tolist())

# ------------------------------------------
# 📊 模块 1：绝对净值与水下回撤图 (Underwater Chart)
# ------------------------------------------
st.subheader("📈 资产配置与风险度量 (Risk & Drawdown)", anchor="risk-drawdown")

# 🌟 核心升级：AUM 实时化。第一步针对有效子账户，尝试从 futu_broker 获取实时资金。
current_assets = 0.0
broker_api_success = False

# 💡 预留给 futu_broker 的实时查询接口插槽
try:
    # 🚨 取消下方的注释并替换为您真实的模块路径即可启用 broker 直连
    # from brokers.futu_broker import FutuBroker 
    # broker_instance = FutuBroker()
    # 
    # for acc_id in valid_acc_ids:
    #     live_data = broker_instance.get_account_funds(acc_id) 
    #     if live_data:
    #         val = float(live_data.get('total_assets', 0.0))
    #         curr = str(live_data.get('currency', 'USD')).upper()
    #         if curr == 'HKD':
    #             val /= HKD_TO_USD_RATE
    #         current_assets += val
    # broker_api_success = True
    pass
except Exception as e:
    # 若 broker 未初始化或发生异常，静默跳过，将在下方自动回退到数据库快照
    pass

# 🚨 防御性回退：若 futu_broker 查询未启用或发生网络异常，仅核算已过滤过有效账户的本地数据库快照
if not broker_api_success and not df_funds.empty:
    for _, row in df_funds.iterrows():
        val = float(row.get('total_assets', 0.0))
        curr = str(row.get('currency', 'USD')).upper()
        if curr == 'HKD':
            val /= HKD_TO_USD_RATE
        current_assets += val

max_dd = 0.0
df_agg = pd.DataFrame()

if not df_hist.empty:
    # 透视表 + 向前填充 (解决多账户时间戳异步导致的断层式虚假暴跌)
    df_pivot = df_hist.pivot_table(index='timestamp', columns='account_id', values='total_assets')
    df_pivot = df_pivot.ffill().fillna(0)
    
    # 统一换算美元
    for col in df_pivot.columns:
        if col in hk_acc_ids or str(col) in hk_acc_ids:
            df_pivot[col] = df_pivot[col] / HKD_TO_USD_RATE
    
    df_agg = pd.DataFrame({'total_assets': df_pivot.sum(axis=1)}).reset_index()
    df_agg['datetime'] = pd.to_datetime(df_agg['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    # 计算 HWM 和 Drawdown
    df_agg['HWM'] = df_agg['total_assets'].cummax()
    df_agg['Drawdown'] = (df_agg['total_assets'] - df_agg['HWM']) / df_agg['HWM'] * 100
    max_dd = df_agg['Drawdown'].min()
    
    # 如果所有账户资金意外为空，作为最后兜底使用历史表最后一行
    if current_assets == 0.0 and not df_agg.empty:
        current_assets = df_agg['total_assets'].iloc[-1]
    
# 顶层核心 KPI
c1, c2, c3, c4 = st.columns(4)
c1.metric("GLOBAL AUM (USD)", f"$ {current_assets:,.2f}", "实时跨币种精确核算")
c2.metric("MAX DRAWDOWN", f"{max_dd:.2f}%", delta="风险熔断极值" if max_dd < -5.0 else "安全", delta_color="inverse")

# 胜率与交易统计
win_rate = 0.0
if not df_trades.empty:
    buy_trades = df_trades[df_trades['action'] == 'BUY']
    sell_trades = df_trades[df_trades['action'] == 'SELL']
    c3.metric("TOTAL TRADES", f"{len(df_trades)} 笔", f"买: {len(buy_trades)} | 卖: {len(sell_trades)}")
    
uptime_str = "🟢 ONLINE"
if not df_sys.empty and 'uptime_sec' in df_sys.columns:
    uptime_sec = df_sys['uptime_sec'].iloc[-1]
    if uptime_sec > 0:
        days, remainder = divmod(uptime_sec, 86400)
        hours, _ = divmod(remainder, 3600)
        uptime_str = f"🟢 运行 {int(days)}天 {int(hours)}时"
c4.metric("SYSTEM UPTIME", uptime_str, "稳定运行中")

# ------------------------------------------
# 📑 模块 1.2：自动生成大屏量化战报 (Auto-generated Report)
# ------------------------------------------
with st.expander("📑 点击展开《Quant Empire 智能综合战报》(Executive Summary Report)", expanded=False):
    if not df_trades.empty:
        total_trades = len(df_trades)            
        if 'realized_pnl' in df_trades.columns:
            closed_trades = df_trades[df_trades['realized_pnl'].notna() & (df_trades['realized_pnl'] != 0)].copy()
        else:
            closed_trades = pd.DataFrame()
        
        if not closed_trades.empty:
            winning_trades = closed_trades[closed_trades['realized_pnl'] > 0]
            win_rate = len(winning_trades) / len(closed_trades) * 100
            
            def to_usd(row):
                val = float(row.get('realized_pnl', 0.0))
                return val / HKD_TO_USD_RATE if str(row.get('symbol', '')).startswith('HK.') else val
            
            closed_trades['pnl_usd'] = closed_trades.apply(to_usd, axis=1)
            total_realized_pnl = closed_trades['pnl_usd'].sum()
            
            best_trade = closed_trades.loc[closed_trades['pnl_usd'].idxmax()] if not closed_trades.empty else None
            worst_trade = closed_trades.loc[closed_trades['pnl_usd'].idxmin()] if not closed_trades.empty else None
            
            best_trade_str = f"**{best_trade.get('symbol', 'UNK')}** (盈利 `${best_trade['pnl_usd']:,.2f}`)" if best_trade is not None else "暂无"
            worst_trade_str = f"**{worst_trade.get('symbol', 'UNK')}** (亏损 `${worst_trade['pnl_usd']:,.2f}`)" if worst_trade is not None else "暂无"
        else:
            win_rate = 0.0
            total_realized_pnl = 0.0
            best_trade_str = "暂无"
            worst_trade_str = "暂无"

        # 算力耗费
        total_cost = 0.0
        if not df_tokens.empty:
            def calc_cost(row):
                m_name = row.get('model_name', 'default')
                rates = GLOBAL_PRICING_RATES.get(m_name, GLOBAL_PRICING_RATES["default"])
                p_tok = row.get('prompt_tokens', 0)
                c_tok = row.get('completion_tokens', 0)
                return (p_tok / 1e6 * rates["in"]) + (c_tok / 1e6 * rates["out"])
            df_tokens['cost_usd'] = df_tokens.apply(calc_cost, axis=1)
            total_cost = df_tokens['cost_usd'].sum()
            
        unrealized_pl = 0.0
        if not df_funds.empty and 'unrealized_pl' in df_funds.columns:
            def fund_to_usd(row):
                val = float(row.get('unrealized_pl', 0.0))
                return val / HKD_TO_USD_RATE if str(row.get('currency', '')).upper() == 'HKD' else val
            unrealized_pl = df_funds.apply(fund_to_usd, axis=1).sum()

        st.markdown(f"""
        ### 🏆 Quant Empire 战区执行摘要 (Executive Summary)
        *报告生成时间: {datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')} (UTC+8)*

        #### 1. 💰 核心财务指标
        - **全局总资产 (AUM)**: `${current_assets:,.2f}`
        - **账面浮动盈亏 (Unrealized PnL)**: `${unrealized_pl:,.2f}`
        - **累计已实现盈亏 (Realized PnL)**: `${total_realized_pnl:,.2f}`
        - **历史最大回撤 (Max Drawdown)**: `{max_dd:.2f}%`

        #### 2. 🎯 胜率与极值分析
        - **策略胜率 (Win Rate)**: `{win_rate:.1f}%` (基于产生真实盈亏的闭环订单)
        - **总执行单数**: `{total_trades}` 笔
        - **🏆 最佳战役**: {best_trade_str}
        - **🩸 最痛止损**: {worst_trade_str}

        #### 3. 🤖 AI 大脑状态与算力开销
        - **内阁决策总次数**: `{len(df_ai)}` 次
        - **AI 算力总消耗**: `${total_cost:.4f}`
        - **单次决策平均成本**: `${total_cost / len(df_ai) if len(df_ai) > 0 else 0:.4f}`
        """)
    else:
        st.info("⏳ 暂无足够的交易流水生成战报。请等待系统完成真实交割。")

# ------------------------------------------
# 🏦 模块 1.5：子账户资金矩阵 (Account Matrix)
# ------------------------------------------
if not df_accounts.empty and not df_funds.empty:
    st.markdown("##### 🏦 子账户资金矩阵 (Account Matrix)")
    
    df_acc_tmp = df_accounts.copy()
    df_fund_tmp = df_funds.copy()
    df_acc_tmp['acc_id_str'] = df_acc_tmp['acc_id'].astype(str)
    df_fund_tmp['acc_id_str'] = df_fund_tmp['acc_id'].astype(str)
    
    # 🌟 核心修复：将 inner join 改为 right join，即使子账户未在 broker_accounts 中注册，也能在卡片中正常显示其资金
    df_acc_info = pd.merge(df_acc_tmp, df_fund_tmp, on='acc_id_str', how='right')
    
    cols = st.columns(len(df_acc_info))
    for i, (idx, row) in enumerate(df_acc_info.iterrows()):
        with cols[i]:
            acc_id_val = row.get('acc_id_x', row.get('acc_id_y', 'UNKNOWN'))
            currency = str(row.get('currency', 'USD')).upper()
            curr_sym = "HK$" if currency == "HKD" else "$"
            
            st.markdown(f"""
<div style='background: var(--secondary-background-color); padding: 15px; border-radius: 8px; border-top: 4px solid #8B5CF6; box-shadow: 0 2px 5px rgba(0,0,0,0.05); margin-bottom: 15px;'>
<div style='margin-bottom: 5px;'>
    <strong style='font-size: 1.1em;'>{row.get('security_firm', 'Broker')}</strong> | <span style='color: gray;'>{acc_id_val}</span>
</div>
<div style='font-size: 0.85em; color: gray; margin-bottom: 10px;'>
    环境: {row.get('trd_env', 'N/A')} | 币种: {currency}
</div>
<div style='font-size: 0.95em; line-height: 1.6;'>
    总资产: <b>{row.get('total_assets', 0.0):,.2f}</b><br>
    可用现金: <b style='color: #10B981;'>{row.get('cash', 0.0):,.2f}</b><br>
    持仓市值: <b>{row.get('market_val', 0.0):,.2f}</b><br>
    冻结资金: <b style='color: #EF4444;'>{row.get('frozen_cash', 0.0):,.2f}</b>
</div>
</div>
""", unsafe_allow_html=True)

if not df_agg.empty:
    # 1. 独立渲染资产净值画布
    min_asset = df_agg['total_assets'].min()
    max_asset = df_agg['total_assets'].max()
    padding = (max_asset - min_asset) * 0.1 if max_asset > min_asset else (max_asset * 0.01 if max_asset > 0 else 1.0)
    
    fig_assets = go.Figure()
    fig_assets.add_trace(go.Scatter(x=df_agg['datetime'], y=df_agg['total_assets'], name='Total Assets', line=dict(color='#2962FF', width=2)))
    
    fig_assets.update_layout(
        height=350, margin=dict(l=0, r=0, t=10, b=0), showlegend=False,
        yaxis=dict(
            title_text="Total Assets ($)", 
            range=[min_asset - padding, max_asset + padding],
            tickformat=",.2f"
        )
    )
    st.plotly_chart(fig_assets, use_container_width=True)

    # 2. 独立渲染水下回撤画布
    fig_dd = go.Figure()
    fig_dd.add_trace(go.Scatter(x=df_agg['datetime'], y=df_agg['Drawdown'], name='Drawdown (%)', line=dict(color='#EF4444', width=1)))
    
    fig_dd.update_layout(
        height=150, margin=dict(l=0, r=0, t=10, b=0), showlegend=False,
        yaxis=dict(
            title_text="Drawdown (%)", 
            autorange=True,
            tickformat=".2f"
        )
    )
    st.plotly_chart(fig_dd, use_container_width=True)

# ------------------------------------------
# 💼 模块 1.8：持仓矩阵与交割流水 (Portfolio & Ledger)
# ------------------------------------------
st.markdown("---")
st.subheader("💼 投资组合与物理交割管线 (Portfolio & Trade Ledger)", anchor="portfolio-trade-ledger")

tab_pos, tab_trades = st.tabs(["📊 实时持仓矩阵 (Active Positions)", "📜 物理交割流水 (Trade History)"])

with tab_pos:
    if not df_pos.empty:
        df_pos = df_pos.fillna(0)
        pos_container = st.container(height=380)
        pos_cols = pos_container.columns(4)
        
        for i, (_, row) in enumerate(df_pos.iterrows()):
            with pos_cols[i % 4]:
                symbol = row.get('symbol', 'UNKNOWN')
                qty = float(row.get('qty', 0.0))
                market_val = float(row.get('market_val', 0.0))
                avg_cost = float(row.get('avg_cost', row.get('cost_price', 0.0)))
                unrealized_pl = float(row.get('unrealized_pl', 0.0))
                acc_id_val = str(row.get('acc_id', 'UNK')) # 🌟 核心修复 3.1：提取账户信息
                
                curr_sym = "HK$" if symbol.startswith("HK.") else "$"
                current_price = float(row.get('current_price', 0.0))
                if current_price == 0.0 and qty != 0:
                    current_price = market_val / qty
                elif current_price == 0.0:
                    current_price = avg_cost
                    
                pnl_pct = float(row.get('pl_ratio', row.get('unrealized_pnl_pct', 0.0)))
                if pnl_pct == 0.0 and avg_cost > 0:
                    pnl_pct = (current_price - avg_cost) / avg_cost * 100
                
                side = str(row.get('position_side', 'LONG')).upper()
                if qty < 0: side = "SHORT"
                qty = abs(qty)
                
                pnl_color = "#10B981" if unrealized_pl > 0 else "#EF4444" if unrealized_pl < 0 else "#8b949e"
                pnl_sign = "+" if unrealized_pl > 0 else ""
                
                side_bg = "rgba(16, 185, 129, 0.15)" if side == "LONG" else "rgba(239, 68, 68, 0.15)"
                side_color = "#10B981" if side == "LONG" else "#EF4444"
                
                st.markdown(f"""
                <div style='background: var(--secondary-background-color); border: 1px solid rgba(128,128,128,0.2); padding: 16px; border-radius: 12px; margin-bottom: 16px;'>
                    <div style='display: flex; justify-content: space-between; align-items: center; border-bottom: 1px dashed rgba(128,128,128,0.3); padding-bottom: 10px; margin-bottom: 12px;'>
                        <div>
                            <strong style='font-size: 1.25em; color: var(--text-color);'>{symbol}</strong>
                            <div style='font-size: 0.75em; color: gray; margin-top: 2px;'>🏦 账户: {acc_id_val}</div>
                        </div>
                        <span style='background: {side_bg}; color: {side_color}; padding: 4px 8px; border-radius: 6px; font-size: 0.75em; font-weight: bold; letter-spacing: 0.5px;'>{side}</span>
                    </div>
                    <div style='display: flex; justify-content: space-between; margin-bottom: 8px;'>
                        <span style='color: gray; font-size: 0.85em;'>持仓数量 (Qty)</span>
                        <strong style='font-size: 1em; color: var(--text-color); font-family: monospace;'>{qty:,.0f}</strong>
                    </div>
                    <div style='display: flex; justify-content: space-between; margin-bottom: 8px;'>
                        <span style='color: gray; font-size: 0.85em;'>开仓均价 (Avg)</span>
                        <strong style='font-size: 1em; color: var(--text-color); font-family: monospace;'>{curr_sym} {avg_cost:,.3f}</strong>
                    </div>
                    <div style='display: flex; justify-content: space-between; margin-bottom: 16px;'>
                        <span style='color: gray; font-size: 0.85em;'>当前市价 (Mark)</span>
                        <strong style='font-size: 1em; color: var(--text-color); font-family: monospace;'>{curr_sym} {current_price:,.3f}</strong>
                    </div>
                    <div style='background: rgba(0,0,0,0.1); padding: 12px; border-radius: 8px; text-align: center; border: 1px solid rgba(128,128,128,0.1);'>
                        <div style='color: gray; font-size: 0.8em; margin-bottom: 4px; text-transform: uppercase; letter-spacing: 1px;'>未实现盈亏</div>
                        <div style='color: {pnl_color}; font-weight: 800; font-size: 1.2em; font-family: monospace;'>
                            {pnl_sign}{curr_sym}{unrealized_pl:,.2f} <span style='font-size: 0.85em;'>({pnl_sign}{pnl_pct:,.2f}%)</span>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
    else:
        st.info("📭 暂无持仓数据。当前投资组合为空，或数据库尚未同步持仓快照。")

with tab_trades:
    if not df_trades.empty:
        df_t = df_trades.copy()
        df_t['datetime'] = pd.to_datetime(df_t['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
        df_t = df_t.sort_values('timestamp', ascending=False)
        
        if 'qty' in df_t.columns and 'quantity' not in df_t.columns:
            df_t['quantity'] = df_t['qty']
        if 'commission' in df_t.columns and 'fee' not in df_t.columns:
            df_t['fee'] = df_t['commission']
            
        # 🌟 核心修复 3.2：动态检测流水表中是否有 acc_id 字段并加入展示列
        acc_col = 'account_id' if 'account_id' in df_t.columns else ('acc_id' if 'acc_id' in df_t.columns else None)
        
        safe_display_cols = []
        cols_to_check = ['datetime', acc_col, 'symbol', 'action', 'price', 'quantity', 'fee', 'realized_pnl']
        for col in cols_to_check:
            if col and col in df_t.columns:
                safe_display_cols.append(col)
                
        if 'price' in safe_display_cols:
            df_t['price_fmt'] = df_t.apply(lambda x: f"HK$ {x['price']:.3f}" if str(x.get('symbol', '')).startswith('HK.') else f"$ {x['price']:.3f}", axis=1)
            safe_display_cols[safe_display_cols.index('price')] = 'price_fmt'
            
        if 'fee' in safe_display_cols:
            df_t['fee_fmt'] = df_t.apply(lambda x: f"HK$ {x['fee']:.2f}" if str(x.get('symbol', '')).startswith('HK.') else f"$ {x['fee']:.2f}", axis=1)
            safe_display_cols[safe_display_cols.index('fee')] = 'fee_fmt'
            
        if 'realized_pnl' in safe_display_cols:
            df_t['pnl_fmt'] = df_t.apply(
                lambda x: (f"+HK$ {x['realized_pnl']:.2f}" if x['realized_pnl']>0 else f"-HK$ {abs(x['realized_pnl']):.2f}") if str(x.get('symbol', '')).startswith('HK.') else (f"+$ {x['realized_pnl']:.2f}" if x['realized_pnl']>0 else f"-$ {abs(x['realized_pnl']):.2f}"), axis=1
            )
            safe_display_cols[safe_display_cols.index('realized_pnl')] = 'pnl_fmt'
            
        def color_action(val):
            if val == 'BUY': return 'color: #10B981; font-weight: bold'
            if val == 'SELL': return 'color: #EF4444; font-weight: bold'
            return ''
            
        def color_pnl(val):
            if pd.isna(val) or val == 0: return 'color: gray'
            if isinstance(val, (int, float)):
                if val > 0: return 'color: #10B981; font-weight: bold'
                return 'color: #EF4444; font-weight: bold'
            return 'color: gray'

        format_dict = {
            'datetime': lambda x: x.strftime("%Y-%m-%d %H:%M:%S"),
            'price': "$ {:.3f}",
            'quantity': "{:,.0f}",
            'fee': "$ {:.2f}",
            'realized_pnl': "$ {:+.2f}"
        }
        format_dict = {k: v for k, v in format_dict.items() if k in safe_display_cols}
        
        styled_df = df_t[safe_display_cols].style
        
        if 'action' in safe_display_cols:
            styled_df = styled_df.map(color_action, subset=['action'])
            
        styled_df = styled_df.format(format_dict)
            
        if 'realized_pnl' in safe_display_cols:
            styled_df = styled_df.map(color_pnl, subset=['realized_pnl'])
            
        # 动态组装列标题，兼容账户字段的有无
        col_cfg = {
            "datetime": "交割时间",
            "symbol": "交易标的",
            "action": "指令 (Action)",
            "price": "成交均价",
            "quantity": "成交数量",
            "fee": "交易损耗 (Fee)",
            "realized_pnl": "平仓盈亏 (PnL)"
        }
        if acc_col:
            col_cfg[acc_col] = "所属账户"
            
        st.dataframe(
            styled_df,
            use_container_width=True,
            height=350,
            hide_index=True,
            column_config=col_cfg
        )
    else:
        st.info("📭 暂无交割流水。系统尚未产生任何实际订单。")

# ------------------------------------------
# 🧠 模块 2：AI 意识流与复盘散点图 (AI Decision & Memory Matrix)
# ------------------------------------------
st.markdown("---")
st.subheader("🧠 硅谷内阁决策与反思基阵 (AI Swarm Decision & Memory)", anchor="ai-swarm-decision-memory")

if not df_ai.empty:
    df_ai['datetime'] = pd.to_datetime(df_ai['created_at']).dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    if 'action' in df_ai.columns:
        df_action = df_ai[df_ai['action'].isin(['BUY', 'SELL'])]
        
        if not df_action.empty:
            col_ai1, col_ai2 = st.columns([2, 1])
            
            with col_ai1:
                fig_ai = px.scatter(
                    df_action, x="datetime", y="confidence", color="action", size="confidence",
                    hover_data=["symbol", "original_reasoning"],
                    color_discrete_map={"BUY": "#10B981", "SELL": "#EF4444"},
                    title="大模型交易意图置信度散点图 (Confidence Scatter)"
                )
                fig_ai.update_layout(height=400, xaxis_title="时间", yaxis_title="AI 决策置信度 (%)", yaxis_range=[0, 105])
                st.plotly_chart(fig_ai, use_container_width=True)
                
            with col_ai2:
                action_counts = df_ai['action'].value_counts().reset_index()
                action_counts.columns = ['Action', 'Count']
                fig_pie = px.pie(action_counts, values='Count', names='Action', hole=0.4, 
                                 color='Action', color_discrete_map={"BUY": "#10B981", "SELL": "#EF4444", "HOLD": "#9CA3AF"},
                                 title="AI 意图极性分布")
                fig_pie.update_layout(height=400)
                st.plotly_chart(fig_pie, use_container_width=True)
            
    st.markdown("**🗯️ 最新 10 次硅谷专家决策与战后复盘日志：**")
    
    memory_container = st.container(height=500)
    for _, row in df_ai.head(10).iterrows():
        action_val = row.get('action', 'UNKNOWN')
        symbol_val = row.get('symbol', 'UNKNOWN')
        color = "🟢" if action_val == 'BUY' else "🔴" if action_val == 'SELL' else "⚪"
        
        reason_en = str(row.get('original_reasoning', '')).strip()
        reason_zh = str(row.get('translated_reasoning', '')).strip()
        
        if pd.notna(reason_zh) and reason_zh and reason_zh not in ["None", "nan", ""]:
            reason_html = (
                f"<div style='font-family: monospace; font-size: 0.9em; margin-bottom: 6px; color: var(--text-color); opacity: 0.75; line-height: 1.4;'>🇺🇸 {reason_en}</div>\n"
                f"<div style='font-size: 0.95em; color: var(--text-color); opacity: 0.95; border-top: 1px dashed rgba(128,128,128,0.4); padding-top: 6px; line-height: 1.5;'>🇨🇳 {reason_zh}</div>"
            )
        else:
            reason_html = f"<div style='font-size: 0.95em; color: var(--text-color); opacity: 0.95; line-height: 1.5;'>🇨🇳 {reason_en}</div>"

        reflection_html = ""
        lesson = str(row.get('lesson_extracted', '')).strip()
        if pd.notna(lesson) and lesson and lesson not in ["None", "No lesson", "nan"]:
            critique = str(row.get('post_reflection', '')).strip()
            pnl_pct = float(row.get('pnl_percentage', 0.0)) if pd.notna(row.get('pnl_percentage')) else 0.0
            
            pnl_color = "#10B981" if pnl_pct > 0 else "#EF4444" if pnl_pct < 0 else "#9CA3AF"
            pnl_sign = "+" if pnl_pct > 0 else ""
            
            reflection_html = f"""
<div style='margin-top: 12px; padding: 12px; background: rgba(139, 92, 246, 0.08); border-left: 3px solid #8B5CF6; border-radius: 6px;'>
    <div style='font-size: 0.85em; color: #A78BFA; font-weight: bold; margin-bottom: 8px;'>
        🧠 战后反思分析 (RAG Memory) <span style='color: gray; font-weight: normal;'>| 真实盈亏:</span> <span style='color: {pnl_color};'>{pnl_sign}{pnl_pct:.2f}%</span>
    </div>
    <div style='font-size: 0.92em; color: var(--text-color); opacity: 0.95; margin-bottom: 8px; line-height: 1.5;'>
        <strong style='color: #F59E0B;'>💡 提取教训 (Lesson):</strong> {lesson}
    </div>
    <div style='font-size: 0.85em; color: var(--text-color); opacity: 0.75; line-height: 1.5; border-top: 1px dashed rgba(139, 92, 246, 0.3); padding-top: 8px;'>
        <strong style='color: #8B5CF6;'>🔍 深度批判 (Critique):</strong> {critique}
    </div>
</div>
"""

        bg_color = "#10B981" if action_val == "BUY" else "#EF4444" if action_val == "SELL" else "#9CA3AF"
        datetime_str = row['datetime'].strftime('%Y-%m-%d %H:%M:%S') if 'datetime' in row else 'UNKNOWN'
        conf_val = row.get('confidence', 0)

        memory_container.markdown(f"""
<div style='background: var(--secondary-background-color); padding: 12px; border-radius: 6px; margin-bottom: 10px; border-left: 3px solid {bg_color}; box-shadow: 0 2px 5px rgba(0,0,0,0.05);'>
    <div style='margin-bottom: 6px;'>
        <strong style='font-size: 1.05em;'>{color} [{symbol_val}] {action_val} (置信度: {conf_val}%)</strong> 
        <span style='color:gray; font-size:0.85em; float:right;'>{datetime_str}</span>
    </div>
    {reason_html}
    {reflection_html}
</div>
""", unsafe_allow_html=True)
        
# ------------------------------------------
# ⚔️ 模块 6：探员活跃度与兵器谱 (Agent Radar)
# ------------------------------------------
st.markdown("---")
st.subheader("⚔️ 异构探员活跃度与兵器谱调用 (Agent & Tool Analytics)", anchor="agent-tool-analytics")

if not df_tokens.empty:
    def extract_agent_name(plugin_str):
        name = str(plugin_str)
        if "AIAgentStrategy_" in name:
            return name.replace("AIAgentStrategy_", "")
        return name

    df_tk = df_tokens.copy()
    df_tk['agent'] = df_tk['source_plugin'].apply(extract_agent_name)
    
    excluded_agents = ['CIO_Judge', 'RAG_Embedding', 'RAG_DeepSeek', 'RAG_Gemini', 'FinnhubNewsProvider']
    df_agents = df_tk[~df_tk['agent'].isin(excluded_agents)]
    
    col_rad1, col_rad2 = st.columns([1, 1.5])
    
    with col_rad1:
        st.markdown("##### 📡 探员唤醒频次雷达 (Agent Awakening Radar)")
        if not df_agents.empty:
            agent_counts = df_agents['agent'].value_counts().reset_index()
            agent_counts.columns = ['Agent', 'Invocations']
            
            fig_radar = px.line_polar(
                agent_counts.head(8), r='Invocations', theta='Agent', line_close=True,
                color_discrete_sequence=['#EC4899']
            )
            fig_radar.update_traces(fill='toself', opacity=0.7)
            fig_radar.update_layout(
                polar=dict(radialaxis=dict(visible=True, showticklabels=False)),
                showlegend=False, height=350, margin=dict(l=30, r=30, t=30, b=30)
            )
            st.plotly_chart(fig_radar, use_container_width=True)
        else:
            st.info("尚未捕获到具体的探员(Agent)特征调用。")
            
    with col_rad2:
        st.markdown("##### 🛠️ 兵器谱消耗排行榜 (Tool Token Expenditure)")
        cost_df = df_tk.groupby('agent').agg(
            total_tokens=('total_tokens', 'sum'),
            calls=('id', 'count')
        ).reset_index().sort_values('total_tokens', ascending=False)
        
        fig_bar = px.bar(
            cost_df.head(10), x='total_tokens', y='agent', orientation='h',
            color='calls', color_continuous_scale='Purp',
            text_auto=True, title="Token 算力消耗量分布"
        )
        fig_bar.update_traces(texttemplate='%{x:.2s}')
        fig_bar.update_layout(yaxis={'categoryorder':'total ascending'}, height=350, margin=dict(l=0, r=0, t=40, b=0))
        st.plotly_chart(fig_bar, use_container_width=True)

# ------------------------------------------
# 🧊 模块 7：算法执行与微观摩擦分析 (Algo & Slippage)
# ------------------------------------------
st.markdown("---")
st.subheader("🧊 算法执行与微观摩擦分析 (Algo Execution & Slippage)", anchor="algo-execution-slippage")

if not df_trades.empty:
    df_exec = df_trades.copy()
    if 'qty' in df_exec.columns and 'quantity' not in df_exec.columns:
        df_exec['quantity'] = df_exec['qty']
    if 'commission' in df_exec.columns and 'fee' not in df_exec.columns:
        df_exec['fee'] = df_exec['commission']
        
    df_exec['datetime'] = pd.to_datetime(df_exec['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    col_sli1, col_sli2 = st.columns([1.5, 1])
    
    with col_sli1:
        st.markdown("##### 🔪 TWAP 冰山切片执行轨迹 (Execution Timeline)")
        if 'quantity' in df_exec.columns and 'price' in df_exec.columns:
            df_exec['abs_qty'] = df_exec['quantity'].abs()
            fig_twap = px.scatter(
                df_exec, x='datetime', y='price', color='action', size='abs_qty',
                hover_data=['symbol', 'fee'] if 'fee' in df_exec.columns else ['symbol'],
                color_discrete_map={"BUY": "#10B981", "SELL": "#EF4444"},
                size_max=20
            )
            fig_twap.update_layout(height=350, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="成交时间", yaxis_title="成交均价")
            st.plotly_chart(fig_twap, use_container_width=True)
        else:
            st.info("数据结构不完整，无法绘制冰山切片轨迹。")
        
    with col_sli2:
        st.markdown("##### 💸 交易损耗与滑点分布 (Fee & Slippage)")
        if 'fee' in df_exec.columns and not df_exec['fee'].isna().all() and 'price' in df_exec.columns and 'quantity' in df_exec.columns:
            df_exec['trade_value'] = df_exec['price'] * df_exec['quantity'].abs()
            fig_fee = px.scatter(
                df_exec, x='trade_value', y='fee', color='action',
                color_discrete_map={"BUY": "#10B981", "SELL": "#EF4444"},
                log_x=True, 
            )
            fig_fee.update_layout(height=350, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="交易金额 (Log Scale)", yaxis_title="微观损耗 (Fee)")
            st.plotly_chart(fig_fee, use_container_width=True)
        else:
            st.info("数据库中暂无足够的 Commission (Fee) 数据进行损耗测算。")
else:
    st.info("⏳ 暂无交割流水记录，无法生成算法追踪图表。")

# ------------------------------------------
# 🖥️ 模块 3：系统物理引擎遥测 (Telemetry)
# ------------------------------------------
st.markdown("---")
st.subheader("🖥️ 底层物理网关遥测 (System Observability)", anchor="system-observability")

if not df_sys.empty:
    df_sys['datetime'] = pd.to_datetime(df_sys['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    for col in ['disk_usage', 'active_tasks', 'uptime_sec']:
        if col in df_sys.columns:
            df_sys[col] = df_sys[col].bfill().fillna(0)
    
    fig_sys = make_subplots(rows=1, cols=3, subplot_titles=("<b>资源负载 (%)</b>", "<b>API 网络滑点 (ms)</b>", "<b>E事件队列与线程</b>"))
    
    if 'cpu_usage' in df_sys.columns and 'ram_usage' in df_sys.columns:
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['cpu_usage'], name='CPU', line=dict(color='#3B82F6')), row=1, col=1)
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['ram_usage'], name='RAM', line=dict(color='#8B5CF6')), row=1, col=1)
    if 'disk_usage' in df_sys.columns:
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['disk_usage'], name='Disk', line=dict(color='#EF4444', dash='dot')), row=1, col=1)
    
    if 'net_latency_ms' in df_sys.columns and 'proc_latency_ms' in df_sys.columns:
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['net_latency_ms'], name='Net Latency', fill='tozeroy', line=dict(color='#10B981')), row=1, col=2)
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['proc_latency_ms'], name='Proc Latency', fill='tozeroy', line=dict(color='#3B82F6')), row=1, col=2)
    
    if 'queue_size' in df_sys.columns:
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['queue_size'], name='Queue Size', fill='tozeroy', line=dict(color='#F59E0B')), row=1, col=3)
    if 'active_tasks' in df_sys.columns:
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['active_tasks'], name='Active Tasks', line=dict(color='#EC4899')), row=1, col=3)
    
    fig_sys.update_layout(
        height=380, margin=dict(l=0, r=0, t=60, b=0), 
        showlegend=True, 
        legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="center", x=0.5)
    )
    fig_sys.update_yaxes(range=[0, 100], row=1, col=1)
    fig_sys.update_yaxes(rangemode="tozero", row=1, col=2)
    fig_sys.update_yaxes(rangemode="tozero", row=1, col=3)
    
    st.plotly_chart(fig_sys, use_container_width=True)
    
# ------------------------------------------
# 📰 模块 4：全域双语情报流 (Global News Feed)
# ------------------------------------------
st.markdown("---")
st.subheader("📰 全域双语情报流 (Global News Feed)", anchor="global-news-feed")

if not df_news.empty and 'published_ts' in df_news.columns:
    df_news['datetime'] = pd.to_datetime(df_news['published_ts'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    news_container = st.container(height=400)
    
    for _, row in df_news.iterrows():
        pub_time = row['datetime'].strftime('%Y-%m-%d %H:%M') if 'datetime' in row else 'UNKNOWN'
        symbol = row.get('symbol', 'UNKNOWN')
        source = row.get('source', 'UNKNOWN')
        
        title = row.get('translated_title') if pd.notna(row.get('translated_title')) and row.get('translated_title') else row.get('title', '')
        content = row.get('translated_content') if pd.notna(row.get('translated_content')) and row.get('translated_content') else row.get('content', '')
        
        news_container.markdown(f"""
        <div style='background: var(--secondary-background-color); padding: 12px; border-radius: 6px; margin-bottom: 10px; border-left: 3px solid #8B5CF6; box-shadow: 0 2px 5px rgba(0,0,0,0.05);'>
            <div style='margin-bottom: 4px;'>
                <strong style='font-size: 1.05em;'>[{symbol}] {title}</strong> 
            </div>
            <div style='font-size: 0.85em; color: gray; margin-bottom: 6px;'>
                <span>🕒 {pub_time}</span> | <span>📡 来源: {source}</span>
            </div>
            <div style='font-size: 0.9em; opacity: 0.9; line-height: 1.4;'>
                {content}
            </div>
        </div>
        """, unsafe_allow_html=True)
else:
    st.info("📡 暂无最新市场情报或未捕获到发布时间流。")
    
# ------------------------------------------
# 🤖 模块 5：AI 算力与 Token 物理审计账单 (Token Ledger & Cost Est.)
# ------------------------------------------
st.markdown("---")
st.subheader("🤖 AI 算力与 Token 物理审计账单 (Real Token Ledger)", anchor="real-token-ledger")

if not df_tokens.empty:
    def calc_cost_global(row):
        m_name = row.get('model_name', 'default')
        rates = GLOBAL_PRICING_RATES.get(m_name, GLOBAL_PRICING_RATES["default"])
        p_tok = row.get('prompt_tokens', 0)
        c_tok = row.get('completion_tokens', 0)
        return (p_tok / 1e6 * rates["in"]) + (c_tok / 1e6 * rates["out"])
        
    df_tokens['cost_usd'] = df_tokens.apply(calc_cost_global, axis=1)
    
    if 'timestamp' in df_tokens.columns:
        df_tokens['date'] = pd.to_datetime(df_tokens['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai').dt.strftime('%Y-%m-%d')
        daily_cost_df = df_tokens.groupby('date')['cost_usd'].sum().reset_index()
    else:
        daily_cost_df = pd.DataFrame()

    agg_df = df_tokens.groupby(['model_name', 'source_plugin']).agg(
        calls=('id', 'count') if 'id' in df_tokens.columns else ('model_name', 'count'),
        prompt_tokens=('prompt_tokens', 'sum'),
        completion_tokens=('completion_tokens', 'sum'),
        total_tokens=('total_tokens', 'sum'),
        cost_usd=('cost_usd', 'sum') 
    ).reset_index()
    
    total_calls = agg_df['calls'].sum()
    total_tokens_all = agg_df['total_tokens'].sum()
    total_cost_all = agg_df['cost_usd'].sum()
    
    cost_data = []
    for _, row in agg_df.iterrows():
        cost_data.append({
            "驱动引擎 (Model)": f"🤖 {row.get('model_name', 'UNK')}",
            "调用模块 (Plugin)": row.get('source_plugin', 'UNK'),
            "请求次数": row['calls'],
            "输入 Tokens": f"{row.get('prompt_tokens', 0):,}",
            "输出 Tokens": f"{row.get('completion_tokens', 0):,}",
            "精确账单 (USD)": f"${row.get('cost_usd', 0.0):.5f}"
        })
        
    t1, t2, t3, t4 = st.columns(4)
    t1.metric("TOTAL AI CALLS", f"{total_calls} 次", "精确统计")
    t2.metric("TOTAL TOKENS", f"{total_tokens_all / 1000:.1f} k", "Input + Output")
    t3.metric("TOTAL API COST", f"$ {total_cost_all:.4f}", "精确账单总额", delta_color="inverse")
    
    if cost_data:
        top_model = max(cost_data, key=lambda x: float(x["精确账单 (USD)"].replace('$', '')))
        t4.metric("TOP EXPENSE", top_model["精确账单 (USD)"], f"{top_model['驱动引擎 (Model)']}", delta_color="inverse")
    
    col_table, col_chart = st.columns([1.2, 1])
    
    with col_table:
        st.markdown("##### 🔌 各渠道算力与真实费用明细")
        st.dataframe(pd.DataFrame(cost_data), use_container_width=True, hide_index=True)
        
    with col_chart:
        st.markdown("##### 📅 每日账单趋势 (Daily USD Cost)")
        if not daily_cost_df.empty:
            fig_cost = px.bar(
                daily_cost_df, x='date', y='cost_usd', text_auto=True, 
                color_discrete_sequence=['#8B5CF6']
            )
            fig_cost.update_traces(texttemplate='$%{y:.4f}', textposition='outside')
            fig_cost.update_layout(
                height=280, margin=dict(l=0, r=0, t=10, b=0), 
                xaxis_title="", yaxis_title="USD",
                plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)'
            )
            fig_cost.update_xaxes(showgrid=False)
            fig_cost.update_yaxes(showgrid=True, gridcolor='rgba(128,128,128,0.2)')
            st.plotly_chart(fig_cost, use_container_width=True)
        else:
             st.info("尚未累积足够的日粒度消费数据")
else:
    st.info("⏳ 暂无精确 Token 消耗记录。系统在产生新的大模型调用（如新闻汉化或内阁会议）后，将自动开始精确核算。")

# ==========================================
# 🔄 自动刷新状态机守护进程
# ==========================================
if auto_refresh:
    time.sleep(5)
    st.rerun()