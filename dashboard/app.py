import sqlite3
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime

# ==========================================
# ⚙️ 全局配置与样式
# ==========================================
st.set_page_config(
    page_title="Quant Empire | 战略指挥室",
    page_icon="🌌",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 自定义 CSS，让指标卡片更具赛博朋克风
st.markdown("""
<style>
    div[data-testid="metric-container"] {
        background-color: #1E1E2E;
        border: 1px solid #3A3A4A;
        padding: 5% 5% 5% 10%;
        border-radius: 10px;
        box-shadow: 0 4px 6px rgba(0, 0, 0, 0.3);
    }
</style>
""", unsafe_allow_html=True)

DB_PATH = "data/quant_system.db"

# ==========================================
# 💽 数据萃取引擎
# ==========================================
@st.cache_data(ttl=3) # 每 3 秒刷新一次
def load_account_history():
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query("SELECT * FROM account_history ORDER BY timestamp ASC", conn)
        conn.close()
        if not df.empty:
            df['datetime'] = pd.to_datetime(df['timestamp'], unit='s', utc=True).dt.tz_convert('Asia/Shanghai')
        return df
    except Exception:
        return pd.DataFrame()

@st.cache_data(ttl=3)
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
            df['datetime'] = pd.to_datetime(df['created_at'], utc=True).dt.tz_convert('Asia/Shanghai').dt.strftime('%m-%d %H:%M:%S')
        return df
    except Exception:
        return pd.DataFrame()

# ==========================================
# 🎨 渲染主界面
# ==========================================
st.title("🌌 Quant Empire - 战略指挥室 v0.5.1")
st.markdown("实时监控 DeepSeek 异构交易网络的心跳与资金流向。")

df_account = load_account_history()
df_memory = load_ai_memory()

# ------------------------------------------
# 1. 顶部核心数据舱 (HUD)
# ------------------------------------------
if not df_account.empty:
    latest = df_account.iloc[-1]
    
    # 修复总额计算逻辑：只关注最新状态，如果第一条数据异常，不再被带偏
    current_total = latest['total_assets']
    cash = latest['cash']
    positions = latest['positions_value']
    
    # 计算仓位占比
    position_ratio = (positions / current_total * 100) if current_total > 0 else 0

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("帝国总资产 (Total Equity)", f"${current_total:,.2f}")
    col2.metric("可用现金 (Free Cash)", f"${cash:,.2f}")
    col3.metric("持仓市值 (Market Value)", f"${positions:,.2f}")
    col4.metric("仓位负荷 (Exposure)", f"{position_ratio:.1f}%")
else:
    st.warning("⚠️ 暂无账户快照数据，主引擎可能尚未启动，或数据库路径不匹配。")

st.markdown("<br>", unsafe_allow_html=True)

# ------------------------------------------
# 2. 中枢分屏：左侧资金曲线，右侧最新动作
# ------------------------------------------
col_chart, col_feed = st.columns([2, 1])

with col_chart:
    st.subheader("📈 资金净值轨迹 (Equity Curve)")
    if not df_account.empty:
        fig = px.area(
            df_account, 
            x='datetime', 
            y='total_assets',
            color_discrete_sequence=['rgba(0, 255, 127, 0.8)']
        )
        fig.update_layout(
            template="plotly_dark",
            plot_bgcolor='rgba(0,0,0,0)',
            paper_bgcolor='rgba(0,0,0,0)',
            xaxis_title="",
            yaxis_title="总资产",
            height=400,
            margin=dict(l=0, r=0, t=10, b=0)
        )
        st.plotly_chart(fig, use_container_width=True)

with col_feed:
    st.subheader("⚡ 最新交易指令拦截")
    if not df_memory.empty:
        # 过滤出真正的买卖动作，忽略 HOLD
        df_actions = df_memory[df_memory['action'].isin(['BUY', 'SELL'])].head(8)
        if not df_actions.empty:
            for _, row in df_actions.iterrows():
                # 根据买卖方向设定颜色
                color = "green" if row['action'] == 'BUY' else "red"
                icon = "🟢" if row['action'] == 'BUY' else "🔴"
                
                st.markdown(f"""
                <div style='border-left: 4px solid {color}; padding-left: 10px; margin-bottom: 10px; background-color: #1E1E2E; padding: 10px; border-radius: 5px;'>
                    <div style='font-size: 0.8em; color: #888;'>{row['datetime']} | 置信度: {row['confidence']}%</div>
                    <div style='font-weight: bold; font-size: 1.1em;'>{icon} {row['action']} - {row['symbol']}</div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("近期全部为 HOLD 指令，未发现新开仓动作。")

st.markdown("---")

# ------------------------------------------
# 3. 底部探照灯：AI 潜意识与反思矩阵
# ------------------------------------------
st.subheader("🧠 DeepSeek 决策逻辑与 Gemini 海马体反思")

if not df_memory.empty:
    # 只取需要展示的列
    display_df = df_memory[['datetime', 'symbol', 'action', 'confidence', 'original_reasoning', 'lesson_extracted']]
    
    # 定义 Pandas 颜色高亮函数
    def color_action_col(val):
        if val == 'BUY':
            return 'color: #00FF00; font-weight: bold'
        elif val == 'SELL':
            return 'color: #FF0000; font-weight: bold'
        return 'color: #888888'

    # 应用样式并渲染表格
    styled_df = display_df.style.map(color_action_col, subset=['action'])
    
    st.dataframe(
        styled_df,
        column_config={
            "datetime": st.column_config.TextColumn("时间"),
            "symbol": st.column_config.TextColumn("标的"),
            "action": st.column_config.TextColumn("决策"),
            "confidence": st.column_config.ProgressColumn("置信度", format="%d%%", min_value=0, max_value=100),
            "original_reasoning": st.column_config.TextColumn("DeepSeek 盘中思维链", width="large"),
            "lesson_extracted": st.column_config.TextColumn("Gemini 盘后教训检索", width="medium")
        },
        use_container_width=True,
        height=400,
        hide_index=True
    )