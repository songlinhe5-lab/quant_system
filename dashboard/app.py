import os
import json
import sqlite3
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime
from pathlib import Path
import yfinance as yf

# ==========================================
# ⚙️ 全局配置与机构级 UI 样式 (Cyberpunk Dark Theme)
# ==========================================
st.set_page_config(
    page_title="Quant Empire | 战略指挥室",
    page_icon="🌌",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    /* 赛博朋克深空蓝灰主题 */
    .stApp { background-color: #0F111A !important; }
    
    /* 🌟 核心修复：强制全局基础文字为浅色，彻底解决文字隐形问题 */
    .stApp, p, label, .stMarkdown, .stText, span { color: #E2E8F0 !important; }
    h1, h2, h3, h4, h5, h6 { font-family: 'Helvetica Neue', sans-serif; color: #F8FAFC !important; }
    
    /* 顶部 KPI 卡片样式 */
    div[data-testid="metric-container"] {
        background-color: #1A1D2D !important;
        border-left: 4px solid #2962FF !important;
        padding: 15px 20px !important;
        border-radius: 8px !important;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3) !important;
    }
    div[data-testid="metric-container"] label {
        color: #94A3B8 !important;
        font-weight: 600 !important;
        font-family: 'Helvetica Neue', sans-serif !important;
    }
    div[data-testid="metric-container"] div[data-testid="stMetricValue"] {
        color: #F8FAFC !important;
        font-weight: 800 !important;
    }
    
    /* 还原 Metric Delta 的颜色逻辑，不被全局覆盖 */
    div[data-testid="stMetricDelta"] svg, div[data-testid="stMetricDelta"] div {
        color: inherit !important;
    }
    
    /* 区域持仓卡片样式 */
    .region-card-us { 
        border-left: 4px solid #3B82F6 !important; 
        background-color: #1A1D2D !important; 
        padding: 15px; 
        border-radius: 8px; 
        box-shadow: 0 4px 12px rgba(0,0,0,0.3);
    }
    .region-card-hk { 
        border-left: 4px solid #E11D48 !important; 
        background-color: #1A1D2D !important; 
        padding: 15px; 
        border-radius: 8px; 
        box-shadow: 0 4px 12px rgba(0,0,0,0.3);
    }
    
    /* 文字颜色调整 */
    .code-text { color: #F8FAFC !important; font-family: monospace; font-weight: bold;}
    .text-muted { color: #94A3B8 !important; }
    .risk-safe { color: #10B981 !important; font-weight: 800; font-family: monospace;}
    .risk-danger { color: #EF4444 !important; font-weight: 800; font-family: monospace;}
    
    hr { border-color: #2D3748 !important; }
</style>
""", unsafe_allow_html=True)

# 自动寻址数据库
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.path.join(PROJECT_ROOT, "data", "quant_system.db")

# ==========================================
# 💽 数据萃取与清洗引擎 (全面适配 v2.0 数据库)
# ==========================================

@st.cache_data(ttl=2)
def load_current_kpi():
    """🌟 v2.0 新增: 直接从 broker_accounts 读取当前绝对账户状态"""
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query("SELECT SUM(total_assets) as total, SUM(cash) as cash, SUM(positions_val) as pos_val FROM broker_accounts", conn)
        conn.close()
        if not df.empty and pd.notna(df.iloc[0]['total']):
            return df.iloc[0]
        return pd.Series({'total': 0.0, 'cash': 0.0, 'pos_val': 0.0})
    except Exception as e:
        return pd.Series({'total': 0.0, 'cash': 0.0, 'pos_val': 0.0})

@st.cache_data(ttl=5) 
def load_account_history():
    """v2.0 改造: 从 account_history 中按时间戳聚合所有子账户的资产，画图用"""
    try:
        conn = sqlite3.connect(DB_PATH)
        # 按时间戳聚合，适应多账户
        query = """
            SELECT timestamp, SUM(total_assets) as total_assets 
            FROM account_history 
            GROUP BY timestamp 
            ORDER BY timestamp
        """
        df = pd.read_sql_query(query, conn)
        conn.close()
        
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['timestamp'], unit='s', errors='coerce')
            if df['datetime'].dt.tz is None:
                df['datetime'] = df['datetime'].dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
            
            df = df.sort_values('datetime').dropna(subset=['datetime', 'total_assets'])
            
            # 计算日内收益基准
            today_str = datetime.now().strftime('%Y-%m-%d')
            today_data = df[df['datetime'].dt.strftime('%Y-%m-%d') == today_str]
            first_asset_today = today_data.iloc[0]['total_assets'] if not today_data.empty else df.iloc[0]['total_assets']
            
            df['cummax'] = df['total_assets'].cummax()
            df['drawdown'] = (df['total_assets'] - df['cummax']) / df['cummax']
            
            return df, first_asset_today
        return df, 0
    except Exception as e:
        st.error(f"历史数据库读取失败: {e}")
        return pd.DataFrame(), 0

@st.cache_data(ttl=2)
def load_active_holdings() -> dict:
    """🌟 v2.0 终极改造：直接读取 account_positions (State 表)，拒绝算账幻觉"""
    query = """
        SELECT symbol, SUM(qty) as current_qty 
        FROM account_positions 
        GROUP BY symbol 
        HAVING current_qty > 0
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query(query, conn)
        conn.close()
        
        if df.empty:
            return {}
        return dict(zip(df['symbol'], df['current_qty']))
    except Exception as e:
        return {}

@st.cache_data(ttl=2)
def load_ai_memory():
    try:
        conn = sqlite3.connect(DB_PATH)
        # 读取时带上新增的 lesson_extracted 反思字段
        df = pd.read_sql_query("""
            SELECT id, symbol, action, confidence, original_reasoning, lesson_extracted, created_at 
            FROM ai_decision_memory 
            ORDER BY id DESC LIMIT 50
        """, conn)
        conn.close()
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['created_at'], errors='coerce')
            if df['datetime'].dt.tz is None:
                df['datetime'] = df['datetime'].dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
            df['time_str'] = df['datetime'].dt.strftime('%m-%d %H:%M:%S')
        return df
    except Exception:
        return pd.DataFrame()
    
@st.cache_data(ttl=60)
def load_stock_intraday(symbol):
    try:
        yf_symbol = symbol.split('.')[-1] if symbol.startswith("US.") else f"{symbol.split('.')[-1].lstrip('0').zfill(4)}.HK"
        df = yf.download(yf_symbol, period="2d", interval="1m", progress=False)
        if df is not None and not df.empty:
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.droplevel(1)
            df = df.reset_index()
            time_col = 'Datetime' if 'Datetime' in df.columns else 'index'
            if time_col in df.columns:
                if df[time_col].dt.tz is not None:
                    df['datetime'] = df[time_col].dt.tz_convert('Asia/Shanghai')
                else:
                    df['datetime'] = df[time_col].dt.tz_localize('Asia/Shanghai')
                df['price'] = df['Close']
                return df[['datetime', 'price']]
    except Exception: pass
    return pd.DataFrame()

# ==========================================
# 🎨 渲染主界面 (HUD)
# ==========================================
st.title("🌌 QUANT EMPIRE | GLOBAL TELEMETRY HUD")
st.markdown("<span class='text-muted'>实时监控 DeepSeek 跨洋异构交易网络的心跳与资产状态。</span>", unsafe_allow_html=True)

# 聚合最新数据
kpi_data = load_current_kpi()
df_account, first_asset_today = load_account_history()
current_positions = load_active_holdings()
df_memory = load_ai_memory()

# ------------------------------------------
# 1. 战区顶层雷达 (KPI Metrics)
# ------------------------------------------
current_total = kpi_data['total']
cash = kpi_data['cash']
positions_val = kpi_data['pos_val']

position_ratio = (positions_val / current_total * 100) if current_total > 0 else 0
daily_pnl = current_total - first_asset_today if first_asset_today > 0 else 0
daily_pnl_pct = (daily_pnl / first_asset_today) * 100 if first_asset_today > 0 else 0
max_drawdown = df_account['drawdown'].min() * 100 if not df_account.empty else 0

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("GLOBAL AUM (USD)", f"$ {current_total:,.2f}", f"{daily_pnl_pct:+.2f}% (Daily)")
col2.metric("DAILY PNL (USD)", f"$ {daily_pnl:+,.2f}")
col3.metric("FREE CASH (USD)", f"$ {cash:,.2f}")
col4.metric("EXPOSURE WEIGHT", f"{position_ratio:.1f}%")
col5.metric("SYSTEM MAX DD", f"{max_drawdown:.2f}%", delta_color="inverse")

st.markdown("<br>", unsafe_allow_html=True)

# ------------------------------------------
# 2. 中枢分屏：图表引擎与动态持仓
# ------------------------------------------
col_chart, col_feed = st.columns([2.5, 1])

with col_chart:
    st.markdown("### 📈 ALPHA NAV DYNAMICS & ATTRIBUTION")
    
    target_pool = {
        "NO ATTRIBUTION (NAV ONLY)": "NONE", 
        "🇺🇸 NVIDIA": "US.NVDA", "🇺🇸 TESLA": "US.TSLA", "🇺🇸 APPLE": "US.AAPL",
        "🇭🇰 TENCENT": "HK.00700", "🇭🇰 MEITUAN": "HK.03690", "🇭🇰 CHINA LIT": "HK.00772"
    }
    selected_name = st.radio("🔍 波动归因 (Volatility Attribution):", list(target_pool.keys()), horizontal=True)
    
    if not df_account.empty:
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        # 🟢 主轴: 全局折算总资产 (USD)
        fig.add_trace(go.Scatter(
            x=df_account['datetime'], y=df_account['total_assets'], mode='lines',
            line=dict(color='#2962FF', width=3), name='🌐 Global NAV'
        ), secondary_y=False)
        
        # 🟡 副轴: 个股走势
        if selected_name != "NO ATTRIBUTION (NAV ONLY)":
            sym = target_pool[selected_name]
            df_stock = load_stock_intraday(sym)
            if not df_stock.empty:
                currency_sym = "USD" if sym.startswith("US.") else "HKD"
                fig.add_trace(go.Scatter(
                    x=df_stock['datetime'], y=df_stock['price'], mode='lines',
                    line=dict(color='#F59E0B', width=2, dash='dot'), name=f'{selected_name} Price'
                ), secondary_y=True)
        
        # 动态信号点
        if not df_memory.empty:
            df_signals = df_memory[df_memory['action'].isin(['BUY', 'SELL'])].copy()
            if not df_signals.empty:
                df_signals = df_signals.sort_values('datetime')
                merged_signals = pd.merge_asof(df_signals, df_account[['datetime', 'total_assets']], on='datetime', direction='backward')
                buys = merged_signals[merged_signals['action'] == 'BUY']
                sells = merged_signals[merged_signals['action'] == 'SELL']
                
                if not buys.empty:
                    fig.add_trace(go.Scatter(x=buys['datetime'], y=buys['total_assets'], mode='markers', name='BUY SIGNAL', marker=dict(symbol='triangle-up', size=14, color='#10B981', line=dict(width=1, color='#0F111A'))), secondary_y=False)
                if not sells.empty:
                    fig.add_trace(go.Scatter(x=sells['datetime'], y=sells['total_assets'], mode='markers', name='SELL SIGNAL', marker=dict(symbol='triangle-down', size=14, color='#EF4444', line=dict(width=1, color='#0F111A'))), secondary_y=False)

        # 赛博朋克深黑主题设置 (Dark Mode)
        y_min, y_max = df_account['total_assets'].min() * 0.999, df_account['total_assets'].max() * 1.001
        fig.update_layout(
            template="plotly_dark", plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)',
            height=450, margin=dict(l=0, r=0, t=10, b=0),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, font=dict(color="#94A3B8"))
        )
        fig.update_yaxes(title_text="Total Assets (USD)", range=[y_min, y_max], showgrid=True, gridcolor='#1E293B', secondary_y=False)
        if selected_name != "NO ATTRIBUTION (NAV ONLY)":
            fig.update_yaxes(title_text=f"Price ({currency_sym})", showgrid=False, secondary_y=True)
            
        st.plotly_chart(fig, use_container_width=True)

with col_feed:
    st.markdown("### 🛡️ ACTIVE HOLDINGS & FEED")
    
    hk_pos = {k.replace('HK.', ''): v for k, v in current_positions.items() if k.startswith("HK.")}
    us_pos = {k.replace('US.', ''): v for k, v in current_positions.items() if k.startswith("US.")}
    
    st.markdown("<div class='region-card-us'>", unsafe_allow_html=True)
    st.markdown("<span style='color:#3B82F6; font-weight:bold;'>▶ NA REGION (NASDAQ/NYSE)</span>", unsafe_allow_html=True)
    if us_pos:
        for sym, qty in us_pos.items():
            st.markdown(f"<span class='code-text'>[{sym:<6}] ...... {qty:>6} Shs</span>", unsafe_allow_html=True)
    else:
        st.markdown("<span class='text-muted'>Empty Operations.</span>", unsafe_allow_html=True)
    st.markdown("</div><br>", unsafe_allow_html=True)

    st.markdown("<div class='region-card-hk'>", unsafe_allow_html=True)
    st.markdown("<span style='color:#E11D48; font-weight:bold;'>▶ APAC REGION (HKEX)</span>", unsafe_allow_html=True)
    if hk_pos:
        for sym, qty in hk_pos.items():
            st.markdown(f"<span class='code-text'>[{sym:<6}] ...... {qty:>6} Shs</span>", unsafe_allow_html=True)
    else:
        st.markdown("<span class='text-muted'>Empty Operations.</span>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("---")
    
    st.markdown(f"**RISK ENGINE**: <span class='risk-safe'>[🟢 ONLINE]</span>", unsafe_allow_html=True)
    
    if not df_memory.empty:
        df_actions = df_memory[df_memory['action'].isin(['BUY', 'SELL'])].head(3)
        for _, row in df_actions.iterrows():
            color = "#10B981" if row['action'] == 'BUY' else "#EF4444"
            st.markdown(f"""
            <div style='border-left: 2px solid {color}; padding: 4px 10px; margin-bottom: 6px; background-color:#1A1D2D; border-radius:4px; box-shadow: 0 2px 4px rgba(0,0,0,0.2);'>
                <div style='color: {color}; font-weight: bold; font-family: monospace;'>{row['action']} {row['symbol']} (CONF: {row['confidence']}%)</div>
                <div style='color: #94A3B8; font-size: 0.85em;'>{row['time_str']}</div>
            </div>
            """, unsafe_allow_html=True)

# ------------------------------------------
# 3. 底部探照灯：AI 潜意识矩阵
# ------------------------------------------
st.markdown("---")
st.markdown("### 🧠 AI DECISION MATRIX (MEMORY & REFLECTION)")

if not df_memory.empty:
    display_df = df_memory[['time_str', 'symbol', 'action', 'confidence', 'original_reasoning', 'lesson_extracted']]
    
    def color_action_col(val):
        if val == 'BUY': return 'color: #10B981; font-weight: bold'
        elif val == 'SELL': return 'color: #EF4444; font-weight: bold'
        return 'color: #94A3B8'

    styled_df = display_df.style.map(color_action_col, subset=['action'])
    
    st.dataframe(
        styled_df,
        column_config={
            "time_str": st.column_config.TextColumn("TIME (BJT)", width="small"),
            "symbol": st.column_config.TextColumn("TICKER", width="small"),
            "action": st.column_config.TextColumn("ACT"),
            "confidence": st.column_config.ProgressColumn("CONF (%)", format="%d", min_value=0, max_value=100),
            "original_reasoning": st.column_config.TextColumn("DEEPSEEK LOGIC (CHAIN OF THOUGHT)", width="large"),
            "lesson_extracted": st.column_config.TextColumn("GEMINI POST-REFLECTION", width="medium")
        },
        use_container_width=True, height=350, hide_index=True
    )