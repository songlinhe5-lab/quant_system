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
# ⚙️ 全局配置与机构级 UI 样式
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
    .stApp { background-color: #0F111A; }
    div[data-testid="metric-container"] {
        background-color: #1A1D2D;
        border-left: 4px solid #2962FF;
        padding: 15px 20px;
        border-radius: 4px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
    }
    .region-card-us { border-left: 4px solid #3B82F6 !important; background-color: #1A1D2D; padding: 15px; border-radius: 4px; }
    .region-card-hk { border-left: 4px solid #E11D48 !important; background-color: #1A1D2D; padding: 15px; border-radius: 4px; }
    .risk-safe { color: #10B981; font-weight: 800; font-family: monospace;}
    .risk-danger { color: #EF4444; font-weight: 800; font-family: monospace;}
    h1, h2, h3 { font-family: 'Helvetica Neue', sans-serif; color: #E2E8F0; }
    hr { border-color: #2D3748; }
</style>
""", unsafe_allow_html=True)

# 自动寻址数据库
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.path.join(PROJECT_ROOT, "data", "quant_system.db")

# ==========================================
# 💽 数据萃取与清洗引擎
# ==========================================
@st.cache_data(ttl=2) 
def load_account_history():
    try:
        conn = sqlite3.connect(DB_PATH)
        
        # 🛡️ 核心修复：防呆检查，先看看数据库里有没有 positions 这个列
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(account_history)")
        columns = [info[1] for info in cursor.fetchall()]
        
        if 'positions' in columns:
            df = pd.read_sql_query("SELECT timestamp, total_assets, cash, positions_value, positions, hk_assets, us_assets FROM account_history", conn)
        else:
            # 如果没有这个列，就查旧的，并伪造一个空列防止前端报错
            df = pd.read_sql_query("SELECT timestamp, total_assets, cash, positions_value FROM account_history", conn)
            df['positions'] = "{}"
            
        conn.close()
        
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['timestamp'], errors='coerce')
            if df['datetime'].dt.tz is None:
                df['datetime'] = df['datetime'].dt.tz_localize('Asia/Shanghai', ambiguous='infer')
            
            df['total_assets'] = pd.to_numeric(df['total_assets'], errors='coerce')
            df['cash'] = pd.to_numeric(df['cash'], errors='coerce')
            df['positions_value'] = pd.to_numeric(df['positions_value'], errors='coerce')
            
            df = df.sort_values('datetime').dropna(subset=['datetime', 'total_assets'])
            
            today_str = datetime.now().strftime('%Y-%m-%d')
            today_data = df[df['datetime'].dt.strftime('%Y-%m-%d') == today_str]
            first_asset_today = today_data.iloc[0]['total_assets'] if not today_data.empty else df.iloc[0]['total_assets']
            
            df['cummax'] = df['total_assets'].cummax()
            df['drawdown'] = (df['total_assets'] - df['cummax']) / df['cummax']
            
            # 解析最新的一条持仓 JSON
            latest_positions = {}
            if 'positions' in df.columns:
                last_pos_str = df.iloc[-1]['positions']
                if pd.notna(last_pos_str) and isinstance(last_pos_str, str):
                    try:
                        # SQLite 中可能存的是单引号包裹的字符串，替换为双引号解析
                        clean_str = last_pos_str.replace("'", '"')
                        latest_positions = json.loads(clean_str)
                    except Exception: pass
            
            return df, first_asset_today, latest_positions
        return df, 0, {}
    except Exception as e:
        st.error(f"数据库读取失败: {e}")
        return pd.DataFrame(), 0, {}

@st.cache_data(ttl=2)
def load_ai_memory():
    try:
        conn = sqlite3.connect(DB_PATH)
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
    """自适应获取中美个股走势"""
    try:
        if symbol.startswith("US."):
            yf_symbol = symbol.split('.')[-1]
        else:
            code = symbol.split('.')[-1].lstrip('0').zfill(4) 
            yf_symbol = f"{code}.HK"
        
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
st.title("🌐 QUANT EMPIRE | GLOBAL TELEMETRY HUD")
st.markdown("<span style='color:#64748B;'>实时监控 DeepSeek 跨洋异构交易网络的心跳与资产折算流向。</span>", unsafe_allow_html=True)

df_account, first_asset_today, current_positions = load_account_history()
df_memory = load_ai_memory()

# ------------------------------------------
# 1. 战区顶层雷达 (KPI Metrics - USD Base)
# ------------------------------------------
if not df_account.empty:
    latest = df_account.iloc[-1]
    current_total = latest['total_assets']
    cash = latest['cash']
    positions_val = latest['positions_value']
    
    position_ratio = (positions_val / current_total * 100) if current_total > 0 else 0
    daily_pnl = current_total - first_asset_today
    daily_pnl_pct = (daily_pnl / first_asset_today) * 100 if first_asset_today > 0 else 0
    max_drawdown = df_account['drawdown'].min() * 100

    col1, col2, col3, col4, col5 = st.columns(5)
    # 🌟 统一使用 USD 作为底层计价单位展示
    col1.metric("GLOBAL AUM (USD)", f"$ {current_total:,.2f}", f"{daily_pnl_pct:+.2f}% (Daily)")
    col2.metric("DAILY PNL (USD)", f"$ {daily_pnl:+,.2f}")
    col3.metric("FREE CASH (USD)", f"$ {cash:,.2f}")
    col4.metric("EXPOSURE WEIGHT", f"{position_ratio:.1f}%")
    col5.metric("SYSTEM MAX DD", f"{max_drawdown:.2f}%", delta_color="inverse")
else:
    st.warning("⚠️ 暂无账户快照数据，等待主引擎心跳...")

st.markdown("<br>", unsafe_allow_html=True)

# ------------------------------------------
# 2. 中枢分屏：图表引擎与动态持仓
# ------------------------------------------
col_chart, col_feed = st.columns([2.5, 1])

with col_chart:
    st.markdown("### 📈 ALPHA NAV DYNAMICS & ATTRIBUTION")
    
    # 🌟 支持多市场标的的归因雷达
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
            line=dict(color='#2962FF', width=3), name='🌐 Global NAV (USD)'
        ), secondary_y=False)

        # 🔴 主轴: 港股资产 (HKD)
        if 'hk_assets' in df_account.columns:
            fig.add_trace(go.Scatter(
                x=df_account['datetime'], y=df_account['hk_assets'], mode='lines',
                line=dict(color='#E11D48', width=1.5, dash='solid'), name='🇭🇰 HK Assets (HKD)'
            ), secondary_y=False)

        # 🔵 主轴: 美股资产 (USD)
        if 'us_assets' in df_account.columns:
            fig.add_trace(go.Scatter(
                x=df_account['datetime'], y=df_account['us_assets'], mode='lines',
                line=dict(color='#3B82F6', width=1.5, dash='solid'), name='🇺🇸 US Assets (USD)'
            ), secondary_y=False)
        
        # 🟡 副轴: 个股走势
        if selected_name != "NO ATTRIBUTION (NAV ONLY)":
            sym = target_pool[selected_name]
            df_stock = load_stock_intraday(sym)
            if not df_stock.empty:
                currency_sym = "USD" if sym.startswith("US.") else "HKD"
                fig.add_trace(go.Scatter(
                    x=df_stock['datetime'], y=df_stock['price'], mode='lines',
                    line=dict(color='#F59E0B', width=1.5, dash='dot'), name=f'{selected_name} Price'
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

        # 极致暗黑极客主题设置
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
    
    # --- 🌟 双战区实盘仓位雷达 ---
    hk_pos = {k.replace('HK.', ''): v for k, v in current_positions.items() if k.startswith("HK.")}
    us_pos = {k.replace('US.', ''): v for k, v in current_positions.items() if k.startswith("US.")}
    
    st.markdown("<div class='region-card-us'>", unsafe_allow_html=True)
    st.markdown("<span style='color:#3B82F6; font-weight:bold;'>▶ NA REGION (NASDAQ/NYSE)</span>", unsafe_allow_html=True)
    if us_pos:
        for sym, qty in us_pos.items():
            st.markdown(f"<span style='color:#F8FAFC; font-family:monospace;'>[{sym:&lt;6}] ...... {qty:>6} Shs</span>", unsafe_allow_html=True)
    else:
        st.markdown("<span style='color:#64748B;'>Empty Operations.</span>", unsafe_allow_html=True)
    st.markdown("</div><br>", unsafe_allow_html=True)

    st.markdown("<div class='region-card-hk'>", unsafe_allow_html=True)
    st.markdown("<span style='color:#E11D48; font-weight:bold;'>▶ APAC REGION (HKEX)</span>", unsafe_allow_html=True)
    if hk_pos:
        for sym, qty in hk_pos.items():
            st.markdown(f"<span style='color:#F8FAFC; font-family:monospace;'>[{sym:&lt;6}] ...... {qty:>6} Shs</span>", unsafe_allow_html=True)
    else:
        st.markdown("<span style='color:#64748B;'>Empty Operations.</span>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("---")
    
    # 模拟架构风控状态投射
    st.markdown(f"**RISK ENGINE**: <span class='risk-safe'>[🟢 ONLINE]</span>", unsafe_allow_html=True)
    
    if not df_memory.empty:
        df_actions = df_memory[df_memory['action'].isin(['BUY', 'SELL'])].head(3)
        for _, row in df_actions.iterrows():
            color = "#10B981" if row['action'] == 'BUY' else "#EF4444"
            st.markdown(f"""
            <div style='border-left: 2px solid {color}; padding: 4px 10px; margin-bottom: 6px; font-family: monospace; font-size: 0.85em; color: #94A3B8;'>
                <div style='color: {color}; font-weight: bold;'>{row['action']} {row['symbol']} (CONF: {row['confidence']}%)</div>
                <div>{row['time_str']}</div>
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
        return 'color: #64748B'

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