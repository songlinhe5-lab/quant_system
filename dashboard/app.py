import os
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
# ⚙️ 全局配置与赛博朋克样式
# ==========================================
st.set_page_config(
    page_title="Quant Empire | 战略指挥室",
    page_icon="🌌",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    div[data-testid="metric-container"] {
        background-color: #1A1B26;
        border: 1px solid #292E42;
        padding: 15px;
        border-radius: 8px;
        box-shadow: 0 4px 6px rgba(0, 0, 0, 0.2);
    }
    .risk-safe { color: #00FF7F; font-weight: bold; }
    .risk-warn { color: #FF9E64; font-weight: bold; }
    .risk-danger { color: #F7768E; font-weight: bold; }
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
        df = pd.read_sql_query("SELECT timestamp, total_assets, cash, positions_value FROM account_history", conn)
        conn.close()
        
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['timestamp'], errors='coerce')
            if df['datetime'].dt.tz is None:
                df['datetime'] = df['datetime'].dt.tz_localize('Asia/Shanghai', ambiguous='infer')
            
            df['total_assets'] = pd.to_numeric(df['total_assets'], errors='coerce')
            df['cash'] = pd.to_numeric(df['cash'], errors='coerce')
            df['positions_value'] = pd.to_numeric(df['positions_value'], errors='coerce')
            
            df = df.sort_values('datetime').dropna(subset=['datetime', 'total_assets'])
            
            # 计算衍生指标：今日初始资金、最大回撤
            today_str = datetime.now().strftime('%Y-%m-%d')
            today_data = df[df['datetime'].dt.strftime('%Y-%m-%d') == today_str]
            first_asset_today = today_data.iloc[0]['total_assets'] if not today_data.empty else df.iloc[0]['total_assets']
            
            df['cummax'] = df['total_assets'].cummax()
            df['drawdown'] = (df['total_assets'] - df['cummax']) / df['cummax']
            
            return df, first_asset_today
        return df, 0
    except Exception:
        return pd.DataFrame(), 0

@st.cache_data(ttl=2)
def load_ai_memory():
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query("""
            SELECT id, symbol, action, confidence, original_reasoning, lesson_extracted, created_at 
            FROM ai_decision_memory 
            ORDER BY id DESC LIMIT 100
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
    
st.cache_data(ttl=60) # 缓存 1 分钟
def load_stock_intraday(symbol_hk):
    """从雅虎拉取个股当天 1 分钟级 K 线，用于和净值对比"""
    try:
        # 将 HK.00700 转换为 0700.HK 格式
        code = symbol_hk.split('.')[-1].lstrip('0').zfill(4) 
        yf_symbol = f"{code}.HK"
        
        df = yf.download(yf_symbol, period="2d", interval="1m", progress=False)
        if df is not None and not df.empty:
            # 🔪 核心降维打击：如果是最新版 yfinance 产生的双层表头，直接砍掉股票代码那一层！
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.droplevel(1)
                
            df = df.reset_index()
            # 兼容处理多重索引和时间列名 (Datetime 或 index)
            time_col = 'Datetime' if 'Datetime' in df.columns else 'index'
            if time_col in df.columns:
                # 处理时区对齐
                if df[time_col].dt.tz is not None:
                    df['datetime'] = df[time_col].dt.tz_convert('Asia/Shanghai')
                else:
                    df['datetime'] = df[time_col].dt.tz_localize('Asia/Shanghai')
                
                df['price'] = df['Close']
                
                return df[['datetime', 'price']]
    except Exception as e:
        pass
    return pd.DataFrame()

# ==========================================
# 🎨 渲染主界面 (HUD)
# ==========================================
st.title("🌌 Quant Empire - 战略指挥室 v0.5.2")
st.markdown("实时监控 DeepSeek 异构交易网络的心跳与资金流向。")

df_account, first_asset_today = load_account_history()
df_memory = load_ai_memory()

# ------------------------------------------
# 1. 战区顶层雷达 (KPI Metrics)
# ------------------------------------------
if not df_account.empty:
    latest = df_account.iloc[-1]
    
    current_total = latest['total_assets']
    cash = latest['cash']
    positions = latest['positions_value']
    
    # 架构数据投影：计算仓位、日内盈亏、最大回撤
    position_ratio = (positions / current_total * 100) if current_total > 0 else 0
    daily_pnl = current_total - first_asset_today
    daily_pnl_pct = (daily_pnl / first_asset_today) * 100 if first_asset_today > 0 else 0
    max_drawdown = df_account['drawdown'].min() * 100

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("帝国总资产 (Total Equity)", f"HK$ {current_total:,.2f}", f"{daily_pnl_pct:+.2f}% (今日)")
    col2.metric("日内盈亏 (Daily PnL)", f"HK$ {daily_pnl:+,.2f}")
    col3.metric("重火力现金 (Free Cash)", f"HK$ {cash:,.2f}")
    col4.metric("仓位暴露度 (Exposure)", f"{position_ratio:.1f}%")
    col5.metric("系统最大回撤 (Max DD)", f"{max_drawdown:.2f}%", delta_color="inverse")
else:
    st.warning("⚠️ 暂无账户快照数据，等待主引擎心跳...")

st.markdown("<br>", unsafe_allow_html=True)

# ------------------------------------------
# 2. 中枢分屏：左侧高精度曲线与归因，右侧指令流
# ------------------------------------------
col_chart, col_feed = st.columns([2.5, 1])

with col_chart:
    st.subheader("📈 资金净值轨迹 vs 个股波动归因")
    
    # 增加互动选项：归因分析选择器
    target_pool = {"无 (纯净资金曲线)": "NONE", "腾讯控股": "HK.00700", "美团-W": "HK.03690", "阅文集团": "HK.00772"}
    selected_name = st.radio("🔍 波动归因 (选择标的，观察其走势与你总资产的共振关系):", list(target_pool.keys()), horizontal=True)
    
    if not df_account.empty:
        # 启用 Plotly 的双 Y 轴架构
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        # 🟢 主轴 (左侧): 帝国总资产
        fig.add_trace(go.Scatter(
            x=df_account['datetime'], 
            y=df_account['total_assets'],
            mode='lines',
            line=dict(color='#00FF7F', width=2),
            fill='tozeroy',
            fillcolor='rgba(0, 255, 127, 0.1)',
            name='总资产 (HK$)'
        ), secondary_y=False)
        
        # 🟡 副轴 (右侧): 个股对比走势
        if selected_name != "无 (纯净资金曲线)":
            sym = target_pool[selected_name]
            df_stock = load_stock_intraday(sym)
            if not df_stock.empty:
                fig.add_trace(go.Scatter(
                    x=df_stock['datetime'], 
                    y=df_stock['price'],
                    mode='lines',
                    line=dict(color='#FFD700', width=1.5, dash='dot'),
                    name=f'{selected_name} 股价'
                ), secondary_y=True)
        
        # 绘制买卖点
        if not df_memory.empty:
            df_signals = df_memory[df_memory['action'].isin(['BUY', 'SELL'])].copy()
            if not df_signals.empty:
                df_signals = df_signals.sort_values('datetime')
                merged_signals = pd.merge_asof(df_signals, df_account[['datetime', 'total_assets']], on='datetime', direction='backward')
                
                buys = merged_signals[merged_signals['action'] == 'BUY']
                sells = merged_signals[merged_signals['action'] == 'SELL']
                
                if not buys.empty:
                    fig.add_trace(go.Scatter(x=buys['datetime'], y=buys['total_assets'], mode='markers', name='BUY', marker=dict(symbol='triangle-up', size=14, color='#00FF00', line=dict(width=1, color='black'))), secondary_y=False)
                if not sells.empty:
                    fig.add_trace(go.Scatter(x=sells['datetime'], y=sells['total_assets'], mode='markers', name='SELL', marker=dict(symbol='triangle-down', size=14, color='#FF0000', line=dict(width=1, color='black'))), secondary_y=False)

        # 动态缩放双轴
        y_min = df_account['total_assets'].min() * 0.999 
        y_max = df_account['total_assets'].max() * 1.001
        
        fig.update_layout(
            template="plotly_dark",
            plot_bgcolor='rgba(0,0,0,0)',
            paper_bgcolor='rgba(0,0,0,0)',
            height=450,
            margin=dict(l=0, r=0, t=10, b=0),
            showlegend=True,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        
        fig.update_yaxes(title_text="总资产 (HK$)", range=[y_min, y_max], showgrid=True, gridcolor='#333', secondary_y=False)
        if selected_name != "无 (纯净资金曲线)":
            fig.update_yaxes(title_text=f"{selected_name} 股价 (HK$)", showgrid=False, secondary_y=True)
            
        st.plotly_chart(fig, use_container_width=True)

with col_feed:
    st.subheader("⚡ 交易指令拦截与风控")
    
    # 模拟架构风控状态投射 (SimpleRisk 状态)
    st.markdown(f"**防火墙状态**: <span class='risk-safe'>🟢 正常运行 (Max Drawdown Limit: 10%)</span>", unsafe_allow_html=True)
    st.markdown("---")
    
    if not df_memory.empty:
        df_actions = df_memory[df_memory['action'].isin(['BUY', 'SELL'])].head(6)
        if not df_actions.empty:
            for _, row in df_actions.iterrows():
                color = "#00FF7F" if row['action'] == 'BUY' else "#F7768E"
                st.markdown(f"""
                <div style='border-left: 3px solid {color}; background-color: #1A1B26; padding: 8px 12px; margin-bottom: 8px; border-radius: 4px;'>
                    <div style='font-size: 0.75em; color: #888;'>{row['time_str']} | 确信度: {row['confidence']}%</div>
                    <div style='font-weight: 600; color: {color};'>{row['action']} {row['symbol']}</div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("近期全部为 HOLD 指令。")

# ------------------------------------------
# 3. 底部探照灯：AI 潜意识矩阵
# ------------------------------------------
st.markdown("---")
st.subheader("🧠 DeepSeek 决策逻辑与 Gemini 海马体反思")

if not df_memory.empty:
    display_df = df_memory[['time_str', 'symbol', 'action', 'confidence', 'original_reasoning', 'lesson_extracted']]
    
    def color_action_col(val):
        if val == 'BUY': return 'color: #00FF7F; font-weight: bold'
        elif val == 'SELL': return 'color: #F7768E; font-weight: bold'
        return 'color: #888888'

    styled_df = display_df.style.map(color_action_col, subset=['action'])
    
    st.dataframe(
        styled_df,
        column_config={
            "time_str": st.column_config.TextColumn("时间 (BJT)"),
            "symbol": st.column_config.TextColumn("作战标的"),
            "action": st.column_config.TextColumn("指令"),
            "confidence": st.column_config.ProgressColumn("置信度", format="%d%%", min_value=0, max_value=100),
            "original_reasoning": st.column_config.TextColumn("DeepSeek 盘中思维链", width="large"),
            "lesson_extracted": st.column_config.TextColumn("Gemini 盘后教训检索", width="medium")
        },
        use_container_width=True,
        height=350,
        hide_index=True
    )