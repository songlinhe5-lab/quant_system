import os
import sqlite3
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timezone, timedelta
from pathlib import Path
import yaml
import yfinance as yf

# ==========================================
# ⚙️ 全局配置与外部 CSS 加载
# ==========================================
st.set_page_config(
    page_title="Quant Empire | 战略指挥室",
    page_icon="🌌",
    layout="wide",
    initial_sidebar_state="expanded" # 默认展开侧边栏以便控制
)

def load_local_css(file_name: str):
    """动态读取并挂载外部 CSS 样式文件"""
    css_path = Path(__file__).parent / file_name
    if css_path.exists():
        with open(css_path, "r", encoding="utf-8") as f:
            st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)
    else:
        st.warning(f"⚠️ 找不到样式文件: {file_name}")

# 载入外部固定样式
load_local_css("style.css")

# 自动寻址数据库
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.path.join(PROJECT_ROOT, "data", "quant_system.db")

# 🌟 动态读取 YAML 配置文件
@st.cache_data(ttl=10)
def load_system_config():
    try:
        with open("config.yaml", "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except Exception as e:
        return {}

# ==========================================
# 💽 数据萃取与清洗引擎 (全面动态适配多账户)
# ==========================================
@st.cache_data(ttl=2)
def get_available_accounts():
    """获取所有账户，并挂钩 YAML 进行第一层白名单过滤"""
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query(
            "SELECT account_id, broker_name, market, env, currency, total_assets, cash, buying_power FROM broker_accounts", 
            conn
        )
        conn.close()
        
        # 🌟 核心过滤：左侧栏可选范围挂钩 YAML 配置
        config = load_system_config()
        display_accounts = config.get("system", {}).get("display_accounts", [])
        if display_accounts and not df.empty:
            display_accounts_str = [str(acc) for acc in display_accounts]
            df = df[df['account_id'].astype(str).isin(display_accounts_str)]
            
        return df
    except Exception:
        return pd.DataFrame()

@st.cache_data(ttl=2)
def load_accounts():
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query("SELECT * FROM broker_accounts", conn)
        conn.close()
        
        config = load_system_config()
        display_accounts = config.get("system", {}).get("display_accounts", [])
        if display_accounts and not df.empty:
            display_accounts_str = [str(acc) for acc in display_accounts]
            df = df[df['account_id'].astype(str).isin(display_accounts_str)]
            
        return df
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=2)
def load_positions():
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query("SELECT * FROM account_positions", conn)
        conn.close()
        
        config = load_system_config()
        display_accounts = config.get("system", {}).get("display_accounts", [])
        if display_accounts and not df.empty:
            display_accounts_str = [str(acc) for acc in display_accounts]
            df = df[df['account_id'].astype(str).isin(display_accounts_str)]
            
        return df
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=2)
def load_current_kpi(selected_accounts: tuple):
    try:
        conn = sqlite3.connect(DB_PATH)
        if not selected_accounts:
            query = "SELECT SUM(total_assets) as total, SUM(cash) as cash, SUM(positions_val) as pos_val FROM broker_accounts"
            df = pd.read_sql_query(query, conn)
        else:
            placeholders = ','.join(['?'] * len(selected_accounts))
            query = f"SELECT SUM(total_assets) as total, SUM(cash) as cash, SUM(positions_val) as pos_val FROM broker_accounts WHERE account_id IN ({placeholders})"
            df = pd.read_sql_query(query, conn, params=selected_accounts)
        conn.close()
        
        if not df.empty and pd.notna(df.iloc[0]['total']):
            return df.iloc[0]
        return pd.Series({'total': 0.0, 'cash': 0.0, 'pos_val': 0.0})
    except Exception as e:
        return pd.Series({'total': 0.0, 'cash': 0.0, 'pos_val': 0.0})

@st.cache_data(ttl=5) 
def load_account_history(selected_accounts: tuple):
    try:
        conn = sqlite3.connect(DB_PATH)
        
        if not selected_accounts:
            query_agg = "SELECT timestamp, SUM(total_assets) as total_assets FROM account_history GROUP BY timestamp ORDER BY timestamp"
            df_agg = pd.read_sql_query(query_agg, conn)
            query_ind = "SELECT account_id, timestamp, total_assets FROM account_history ORDER BY timestamp"
            df_ind = pd.read_sql_query(query_ind, conn)
        else:
            placeholders = ','.join(['?'] * len(selected_accounts))
            query_agg = f"SELECT timestamp, SUM(total_assets) as total_assets FROM account_history WHERE account_id IN ({placeholders}) GROUP BY timestamp ORDER BY timestamp"
            df_agg = pd.read_sql_query(query_agg, conn, params=selected_accounts)
            query_ind = f"SELECT account_id, timestamp, total_assets FROM account_history WHERE account_id IN ({placeholders}) ORDER BY timestamp"
            df_ind = pd.read_sql_query(query_ind, conn, params=selected_accounts)
            
        conn.close()
        
        first_asset_today = 0
        if not df_agg.empty:
            df_agg['datetime'] = pd.to_datetime(df_agg['timestamp'], unit='s', errors='coerce')
            if df_agg['datetime'].dt.tz is None:
                df_agg['datetime'] = df_agg['datetime'].dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
            
            df_agg = df_agg.sort_values('datetime').dropna(subset=['datetime', 'total_assets'])
            
            today_str = datetime.now().strftime('%Y-%m-%d')
            today_data = df_agg[df_agg['datetime'].dt.strftime('%Y-%m-%d') == today_str]
            first_asset_today = today_data.iloc[0]['total_assets'] if not today_data.empty else df_agg.iloc[0]['total_assets']
            
            df_agg['cummax'] = df_agg['total_assets'].cummax()
            df_agg['drawdown'] = (df_agg['total_assets'] - df_agg['cummax']) / df_agg['cummax']
            
        if not df_ind.empty:
            df_ind['datetime'] = pd.to_datetime(df_ind['timestamp'], unit='s', errors='coerce')
            if df_ind['datetime'].dt.tz is None:
                df_ind['datetime'] = df_ind['datetime'].dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
            df_ind = df_ind.sort_values('datetime').dropna(subset=['datetime', 'total_assets'])
            
        return df_agg, df_ind, first_asset_today
    except Exception as e:
        return pd.DataFrame(), pd.DataFrame(), 0

@st.cache_data(ttl=2)
def load_active_holdings(selected_accounts: tuple) -> dict:
    try:
        conn = sqlite3.connect(DB_PATH)
        if not selected_accounts:
            query = "SELECT symbol, SUM(qty) as current_qty FROM account_positions GROUP BY symbol HAVING current_qty > 0"
            df = pd.read_sql_query(query, conn)
        else:
            placeholders = ','.join(['?'] * len(selected_accounts))
            query = f"SELECT symbol, SUM(qty) as current_qty FROM account_positions WHERE account_id IN ({placeholders}) GROUP BY symbol HAVING current_qty > 0"
            df = pd.read_sql_query(query, conn, params=selected_accounts)
        conn.close()
        
        if df.empty: return {}
        return dict(zip(df['symbol'], df['current_qty']))
    except Exception as e:
        return {}

@st.cache_data(ttl=2)
def load_ai_memory():
    """读取 AI 决策记忆"""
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

@st.cache_data(ttl=2)
def load_trade_ledger(selected_accounts: tuple):
    try:
        conn = sqlite3.connect(DB_PATH)
        if not selected_accounts: 
            query = "SELECT order_id, account_id, symbol, action, price, qty, commission, timestamp FROM trade_ledger ORDER BY timestamp DESC LIMIT 50"
            df = pd.read_sql_query(query, conn)
        else:
            placeholders = ','.join(['?'] * len(selected_accounts))
            query = f"SELECT order_id, account_id, symbol, action, price, qty, commission, timestamp FROM trade_ledger WHERE account_id IN ({placeholders}) ORDER BY timestamp DESC LIMIT 50"
            df = pd.read_sql_query(query, conn, params=selected_accounts)
        conn.close()
        
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['timestamp'], unit='s')
            df['datetime'] = df['datetime'].dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
            df['time_str'] = df['datetime'].dt.strftime('%m-%d %H:%M:%S')
        return df
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=5)
def load_market_news():
    try:
        conn = sqlite3.connect(DB_PATH)
        query = "SELECT symbol, title, content, translated_title, translated_content, source, published_ts FROM market_news ORDER BY published_ts DESC LIMIT 100"
        df = pd.read_sql_query(query, conn)
        conn.close()
        
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['published_ts'], unit='s')
            df['datetime'] = df['datetime'].dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
            df['time_str'] = df['datetime'].dt.strftime('%m-%d %H:%M')
        return df
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=3)
def load_system_telemetry():
    """加载最新的系统硬件与遥测状态"""
    try:
        conn = sqlite3.connect(DB_PATH)
        # 加载最近的 60 条记录 (约 5 分钟的遥测数据)
        query = "SELECT timestamp, cpu_usage, ram_usage, api_latency, event_queue_size FROM system_telemetry ORDER BY timestamp DESC LIMIT 60"
        df = pd.read_sql_query(query, conn)
        conn.close()
        
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['timestamp'], unit='s')
            df['datetime'] = df['datetime'].dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
            df = df.sort_values('datetime') # 画图需要升序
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
# 🧠 智能路由：判断当前活跃市场
# ==========================================
def get_default_market_accounts(accounts_df: pd.DataFrame) -> list:
    """根据北京时间，自动匹配当前开盘的资金账户进行默认勾选"""
    tz_utc_8 = timezone(timedelta(hours=8))
    now = datetime.now(tz_utc_8)
    hm = now.hour * 100 + now.minute
    
    target_markets = []
    # 港股时段 (09:30-12:00, 13:00-16:00)
    if (930 <= hm <= 1200) or (1300 <= hm <= 1600):
        target_markets.append("HK")
    # 美股时段 (21:30 - 次日 05:00)
    if (hm >= 2130) or (hm <= 500):
        target_markets.append("US")
        
    # 周末或盘外时间默认展示所有市场
    if now.weekday() >= 5 or not target_markets:
        return accounts_df['account_id'].tolist()
        
    active_accs = accounts_df[accounts_df['market'].isin(target_markets)]['account_id'].tolist()
    return active_accs if active_accs else accounts_df['account_id'].tolist()

# ==========================================
# 🎛️ 侧边栏：多账户矩阵控制台
# ==========================================
st.sidebar.title("🎛️ COMMAND CENTER")
st.sidebar.markdown("---")
st.sidebar.markdown("### 🏦 资金账户隔离视图")

accounts_df = get_available_accounts()
selected_acc_ids = []
show_individual_curves = False
show_account_cards = False

if not accounts_df.empty:
    acc_options = accounts_df['account_id'].tolist()
    default_accs = get_default_market_accounts(accounts_df)
    
    def format_acc(acc_id):
        row = accounts_df[accounts_df['account_id'] == acc_id].iloc[0]
        return f"[{row['market']}] {row['broker_name']} - {acc_id}"
        
    selected_acc_ids = st.sidebar.multiselect(
        "智能勾选活跃子账户 (空=全局展示):",
        options=acc_options,
        default=default_accs,  
        format_func=format_acc,
        help="留空则展现您配置授权下的全部账户底仓与交易流水"
    )
    
    st.sidebar.markdown("---")
    st.sidebar.markdown("### 📊 看板透视选项")
    show_account_cards = st.sidebar.checkbox("💳 展示分账户资金明细 (单行)", value=True)
    show_individual_curves = st.sidebar.checkbox("📈 图表拆解显示单账户资金曲线", value=False)
else:
    st.sidebar.warning("⚠️ 尚未探测到活跃资金账户，等待引擎同步...")

# ==========================================
# 🎨 渲染主界面 (HUD)
# ==========================================
st.title("🌌 QUANT EMPIRE | GLOBAL TELEMETRY HUD")
st.markdown("<span class='text-muted'>实时监控 DeepSeek 跨洋异构交易网络的心跳与资产状态。</span>", unsafe_allow_html=True)

# 🌟 全局穿透防护：若侧边栏为空，则使用 YAML 中白名单过滤后的全部账户，防止查出隐藏空壳账户
effective_acc_ids = selected_acc_ids if selected_acc_ids else (accounts_df['account_id'].tolist() if not accounts_df.empty else ['__EMPTY__'])

kpi_data = load_current_kpi(tuple(effective_acc_ids))
df_account_agg, df_account_ind, first_asset_today = load_account_history(tuple(effective_acc_ids))
current_positions = load_active_holdings(tuple(effective_acc_ids))
df_memory = load_ai_memory() 
df_trades = load_trade_ledger(tuple(effective_acc_ids))

# ------------------------------------------
# 1. 战区顶层雷达 (Global KPI Metrics)
# ------------------------------------------
current_total = kpi_data['total']
cash = kpi_data['cash']
positions_val = kpi_data['pos_val']

position_ratio = (positions_val / current_total * 100) if current_total > 0 else 0
daily_pnl = current_total - first_asset_today if first_asset_today > 0 else 0
daily_pnl_pct = (daily_pnl / first_asset_today) * 100 if first_asset_today > 0 else 0
max_drawdown = df_account_agg['drawdown'].min() * 100 if not df_account_agg.empty else 0

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("GLOBAL AUM (USD)", f"$ {current_total:,.2f}", f"{daily_pnl_pct:+.2f}% (Daily)")
col2.metric("DAILY PNL (USD)", f"$ {daily_pnl:+,.2f}")
col3.metric("FREE CASH (USD)", f"$ {cash:,.2f}")
col4.metric("EXPOSURE WEIGHT", f"{position_ratio:.1f}%")
col5.metric("SYSTEM MAX DD", f"{max_drawdown:.2f}%", delta_color="inverse")

# 🌟 动态分账户明细展示单行卡片
if show_account_cards and selected_acc_ids and not accounts_df.empty:
    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
    acc_cols = st.columns(len(selected_acc_ids))
    for i, acc_id in enumerate(selected_acc_ids):
        acc_info_df = accounts_df[accounts_df['account_id'] == acc_id]
        if acc_info_df.empty: continue
        acc_info = acc_info_df.iloc[0]
        
        market = acc_info['market']
        border_color = "#3B82F6" if market == "US" else "#E11D48" 
        
        with acc_cols[i]:
            st.markdown(f"""
            <div style='background-color: var(--secondary-background-color); padding: 12px 16px; border-radius: 8px; border-left: 4px solid {border_color}; box-shadow: 0 2px 4px rgba(0,0,0,0.05); margin-bottom: 10px;'>
                <div style='color: gray; font-size: 0.85em; font-weight: 600; margin-bottom: 4px;'>
                    [{market}] {acc_info['broker_name']} - {acc_id}
                </div>
                <div style='font-size: 1.25em; font-weight: 800; color: var(--text-color);'>
                    {acc_info['currency']} {acc_info['total_assets']:,.2f}
                </div>
                <div style='font-size: 0.85em; color: var(--text-color); margin-top: 4px;'>
                    <span style='color: gray;'>可用现金:</span> {acc_info['cash']:,.2f} &nbsp;&nbsp; 
                    <span style='color: gray;'>购买力:</span> {acc_info['buying_power']:,.2f}
                </div>
            </div>
            """, unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# ------------------------------------------
# 2. 中枢分屏：图表引擎与动态持仓
# ------------------------------------------
col_chart, col_feed = st.columns([2.5, 1])

with col_chart:
    st.markdown("### 📈 ALPHA NAV DYNAMICS & ATTRIBUTION")
    
    # 🌟 动态归因挂钩：自动读取 config.yaml 里的 watch_list
    system_config = load_system_config()
    watch_list = system_config.get("system", {}).get("watch_list", [])
    target_pool = { "NO ATTRIBUTION (NAV ONLY)": "NONE" }
    
    for sym in watch_list:
        if sym.startswith("US."):
            target_pool[f"🇺🇸 {sym.split('.')[-1]}"] = sym
        elif sym.startswith("HK."):
            target_pool[f"🇭🇰 {sym.split('.')[-1]}"] = sym
        else:
            target_pool[sym] = sym
            
    selected_name = st.radio("🔍 波动归因 (Volatility Attribution):", list(target_pool.keys()), horizontal=True)
    
    if df_account_agg.empty and current_total > 0:
        tz_utc_8 = timezone(timedelta(hours=8))
        now = datetime.now(tz_utc_8)
        df_account_agg = pd.DataFrame([{'datetime': now, 'total_assets': current_total}])
    
    if not df_account_agg.empty:
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        fig.add_trace(go.Scatter(
            x=df_account_agg['datetime'], y=df_account_agg['total_assets'], mode='lines+markers',
            line=dict(color='#2962FF', width=4), marker=dict(size=8), name='🌐 合并聚合净值 (Aggregated)'
        ), secondary_y=False)
        
        if show_individual_curves and not df_account_ind.empty:
            colors = ['#10B981', '#F59E0B', '#8B5CF6', '#EC4899', '#06B6D4']
            for i, acc_id in enumerate(selected_acc_ids):
                acc_df = df_account_ind[df_account_ind['account_id'] == acc_id]
                if not acc_df.empty:
                    fig.add_trace(go.Scatter(
                        x=acc_df['datetime'], y=acc_df['total_assets'], mode='lines+markers',
                        line=dict(color=colors[i % len(colors)], width=1.5, dash='dash'), 
                        marker=dict(size=5), name=f'💳 账户 {acc_id}'
                    ), secondary_y=False)
        
        if selected_name != "NO ATTRIBUTION (NAV ONLY)":
            sym = target_pool[selected_name]
            df_stock = load_stock_intraday(sym)
            if not df_stock.empty:
                currency_sym = "USD" if sym.startswith("US.") else "HKD"
                fig.add_trace(go.Scatter(
                    x=df_stock['datetime'], y=df_stock['price'], mode='lines',
                    line=dict(color='#F59E0B', width=2, dash='dot'), name=f'{selected_name} Price'
                ), secondary_y=True)
        
        if not df_memory.empty and not df_account_agg.empty:
            df_signals = df_memory[df_memory['action'].isin(['BUY', 'SELL'])].copy()
            if not df_signals.empty:
                df_signals = df_signals.sort_values('datetime')
                merged_signals = pd.merge_asof(
                    df_signals, 
                    df_account_agg[['datetime', 'total_assets']], 
                    on='datetime', 
                    direction='nearest' 
                )
                
                merged_signals['total_assets'] = merged_signals['total_assets'].fillna(current_total if current_total > 0 else 100000)

                buys = merged_signals[merged_signals['action'] == 'BUY']
                sells = merged_signals[merged_signals['action'] == 'SELL']
                
                if not buys.empty:
                    fig.add_trace(go.Scatter(x=buys['datetime'], y=buys['total_assets'], mode='markers', name='BUY SIGNAL', marker=dict(symbol='triangle-up', size=16, color='#10B981')), secondary_y=False)
                if not sells.empty:
                    fig.add_trace(go.Scatter(x=sells['datetime'], y=sells['total_assets'], mode='markers', name='SELL SIGNAL', marker=dict(symbol='triangle-down', size=16, color='#EF4444')), secondary_y=False)

        y_min, y_max = df_account_agg['total_assets'].min() * 0.995, df_account_agg['total_assets'].max() * 1.005
        if y_min == y_max: 
            y_min, y_max = y_min * 0.9, y_max * 1.1
            
        fig.update_layout(
            height=450, margin=dict(l=0, r=0, t=10, b=0),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        fig.update_yaxes(title_text="Total Assets (USD)", range=[y_min, y_max], showgrid=True, secondary_y=False)
        if selected_name != "NO ATTRIBUTION (NAV ONLY)":
            fig.update_yaxes(title_text=f"Price ({currency_sym})", showgrid=False, secondary_y=True)
            
        st.plotly_chart(fig, use_container_width=True, theme="streamlit")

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
    
    if not df_trades.empty:
        df_recent = df_trades.head(3)
        for _, row in df_recent.iterrows():
            color = "#10B981" if row['action'] == 'BUY' else "#EF4444"
            st.markdown(f"""
            <div style='border-left: 2px solid {color}; padding: 4px 10px; margin-bottom: 6px; background-color: var(--secondary-background-color); border-radius:4px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);'>
                <div style='color: {color}; font-weight: bold; font-family: monospace;'>{row['action']} {row['symbol']} ({row['qty']} @ ${row['price']:.2f})</div>
                <div style='color: gray; font-size: 0.85em;'>{row['time_str']} | Acc: {row['account_id']}</div>
            </div>
            """, unsafe_allow_html=True)
    else:
         st.markdown("<span class='text-muted'>⏳ 等待系统首笔物理交割...</span>", unsafe_allow_html=True)

# ------------------------------------------
# 3. 底部探照灯：双轨制监控矩阵
# ------------------------------------------
st.markdown("---")
tab1, tab2, tab3, tab4 = st.tabs(["🧠 AI DECISION MATRIX (意向)", "🧾 REAL EXECUTIONS (交割)", "📰 MARKET INTELLIGENCE (情报)", "🖥️ SYSTEM TELEMETRY (系统健康度)"])

with tab1:
    if not df_memory.empty:
        display_df = df_memory[['time_str', 'symbol', 'action', 'confidence', 'original_reasoning', 'lesson_extracted']]
        
        def color_action_col(val):
            if val == 'BUY': return 'color: #10B981; font-weight: bold'
            elif val == 'SELL': return 'color: #EF4444; font-weight: bold'
            return '' 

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
    else:
        st.info("暂无 AI 决策记忆。")

with tab2:
    if not df_trades.empty:
        display_trades = df_trades[['time_str', 'account_id', 'symbol', 'action', 'price', 'qty', 'commission']]
        
        def color_trade_col(val):
            if val == 'BUY': return 'color: #10B981; font-weight: bold'
            elif val == 'SELL': return 'color: #EF4444; font-weight: bold'
            return '' 

        styled_trades = display_trades.style.map(color_trade_col, subset=['action'])
        
        st.dataframe(
            styled_trades,
            column_config={
                "time_str": st.column_config.TextColumn("TIME (BJT)", width="small"),
                "account_id": st.column_config.TextColumn("ACCOUNT", width="small"),
                "symbol": st.column_config.TextColumn("TICKER", width="small"),
                "action": st.column_config.TextColumn("ACT"),
                "price": st.column_config.NumberColumn("PRICE", format="$%.3f"),
                "qty": st.column_config.NumberColumn("QTY (SHS)"),
                "commission": st.column_config.NumberColumn("COMMISSION", format="$%.2f")
            },
            use_container_width=True, height=350, hide_index=True
        )
    else:
        st.info("暂无来自券商通道的真实成交回报 (Trade Ledger)。")

with tab3:
    st.markdown("### 📡 实时个股情报流")
    st.markdown("<span class='text-muted'>由 Finnhub & AKShare 提供实时突发侦测，已接入 DeepSeek 神经翻译网络。</span>", unsafe_allow_html=True)
    
    df_news = load_market_news()
    if not df_news.empty:
        grouped = df_news.groupby('symbol')
        
        for symbol, group in grouped:
            latest_time = group.iloc[0]['time_str']
            
            with st.expander(f"📌 {symbol} | 截获 {len(group)} 条最新情报 (最后活跃: {latest_time})", expanded=True):
                for _, row in group.iterrows():
                    display_title = row['translated_title'] if pd.notna(row.get('translated_title')) and row.get('translated_title') else row['title']
                    st.markdown(f"**{display_title}**")
                    st.caption(f"🕒 {row['time_str']} &nbsp;&nbsp;|&nbsp;&nbsp; 📡 来源: `{row['source']}`")
                    
                    display_content = row['translated_content'] if pd.notna(row.get('translated_content')) and row.get('translated_content') else row['content']
                    
                    if display_content and str(display_content) != 'nan' and display_content != display_title:
                        st.markdown(
                            f"<div style='background-color: var(--secondary-background-color); padding: 10px; border-radius: 5px; font-size: 0.9em; border-left: 3px solid #10B981; color: var(--text-color); margin-bottom: 8px;'>"
                            f"{display_content}</div>", 
                            unsafe_allow_html=True
                        )
                    
                    if pd.notna(row.get('title')) and row['title'] != display_title:
                        with st.expander("🌍 查看英文原文 (Original Text)"):
                            st.markdown(f"**{row['title']}**")
                            # 🌟 核心修复：修复了 Python 的致命缩进错误！防止引发 IndentationError 崩溃。
                            if pd.notna(row.get('content')) and row['content']:
                                st.write(row['content'])
                    st.markdown("<div style='height: 5px;'></div>", unsafe_allow_html=True)
    else:
        st.info("🕸️ 暂无捕获到任何最新的市场突发情报。")

with tab4:
    st.markdown("### 🖥️ MISSION CONTROL - 核心系统级遥测")
    st.markdown("<span class='text-muted'>监控服务器物理瓶颈与行情 API 的往返网络延迟，触发 OOM 与网络滑点熔断的绝对指标。</span>", unsafe_allow_html=True)
    
    df_sys = load_system_telemetry()
    if not df_sys.empty:
        latest = df_sys.iloc[-1] # 由于查询后做了升序排序，最新数据在最后
        
        # 顶部 4 个核心遥测指标卡片
        col_t1, col_t2, col_t3, col_t4 = st.columns(4)
        col_t1.metric("🖥️ CPU LOAD", f"{latest['cpu_usage']}%")
        
        ram_delta = "⚠️ OOM RISK!" if latest['ram_usage'] > 85.0 else "✅ Safe"
        col_t2.metric("💾 RAM USAGE", f"{latest['ram_usage']}%", delta=ram_delta, delta_color="inverse" if latest['ram_usage'] > 85.0 else "normal")
        
        api_latency_ms = latest['api_latency'] * 1000
        lag_delta = "⚠️ SEVERE LAG!" if api_latency_ms > 1500 else "⚡ Ultra Fast"
        col_t3.metric("🌐 API LATENCY", f"{api_latency_ms:.0f} ms", delta=lag_delta, delta_color="inverse" if api_latency_ms > 1500 else "normal")
        
        col_t4.metric("📨 EVENT QUEUE BACKLOG", f"{latest['event_queue_size']} msgs")
        
        st.markdown("<br>", unsafe_allow_html=True)
        
        # 使用 Plotly 绘制两张压测图
        fig = make_subplots(rows=1, cols=2, subplot_titles=("<b>硬件资源占用率 (%)</b>", "<b>API 往返延迟 (ms)</b>"))
        
        # 左图：CPU & RAM
        fig.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['cpu_usage'], name='CPU Load', line=dict(color='#3B82F6', width=2)), row=1, col=1)
        fig.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['ram_usage'], name='RAM Usage', line=dict(color='#8B5CF6', width=2)), row=1, col=1)
        
        # 右图：API Latency
        fig.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['api_latency'] * 1000, name='API Latency (ms)', fill='tozeroy', line=dict(color='#10B981', width=2)), row=1, col=2)
        
        fig.update_layout(height=350, margin=dict(l=0, r=0, t=30, b=0), legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="right", x=1))
        fig.update_yaxes(title_text="%", range=[0, 100], row=1, col=1)
        fig.update_yaxes(title_text="Milliseconds (ms)", rangemode="tozero", row=1, col=2)
        
        st.plotly_chart(fig, use_container_width=True, theme="streamlit")
    else:
        st.info("🔄 系统尚未上报遥测数据。请确保底层环境已安装 `pip install psutil`，且主控制程序正在运行...")