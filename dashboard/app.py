import sqlite3
import pandas as pd
import streamlit as st
import plotly.express as px
from datetime import datetime

# ==========================================
# 📊 Quant Empire 全息监控舱 v0.2
# ==========================================

st.set_page_config(page_title="Quant Empire 战略指挥舱", layout="wide", page_icon="🛸")

# 强制暗黑主题 CSS
st.markdown("""
    <style>
    .stApp { background-color: #0E1117; color: #FAFAFA; }
    h1, h2, h3 { color: #00FFCC; }
    </style>
""", unsafe_allow_html=True)

st.title("🛸 Quant Empire | 实时全息监控大屏")
st.markdown("---")

# 1. 挂载时空数据库
DB_PATH = "../data/quant_system.db"  # 假设你在此目录下运行

@st.cache_data(ttl=5) # 每 5 秒自动刷新一次缓存
def load_data():
    try:
        conn = sqlite3.connect(DB_PATH)
        # 拉取资金流水
        df_acc = pd.read_sql_query("SELECT * FROM account_history ORDER BY timestamp ASC", conn)
        if not df_acc.empty:
            df_acc['time'] = pd.to_datetime(df_acc['timestamp'], errors='coerce')
            
        # 拉取 AI 决策记忆
        df_ai = pd.read_sql_query("SELECT * FROM ai_decision_memory ORDER BY created_at DESC LIMIT 50", conn)
        
        # 拉取订单账本
        df_trades = pd.read_sql_query("SELECT * FROM trade_ledger ORDER BY timestamp DESC LIMIT 50", conn)
        
        conn.close()
        return df_acc, df_ai, df_trades
    except Exception as e:
        st.error(f"数据库挂载失败: {e}")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

df_acc, df_ai, df_trades = load_data()

# ==========================================
# 📈 模块一：核心资产雷达
# ==========================================
st.header("💳 资产净值追踪 (NAV)")

if not df_acc.empty:
    latest_assets = df_acc.iloc[-1]['total_assets']
    latest_cash = df_acc.iloc[-1]['cash']
    
    col1, col2, col3 = st.columns(3)
    col1.metric(label="实时总资产", value=f"${latest_assets:,.2f}")
    col2.metric(label="可用现金池", value=f"${latest_cash:,.2f}")
    col3.metric(label="仓位暴露率", value=f"{((latest_assets - latest_cash) / latest_assets * 100):.2f}%")
    
    # 绘制赛博朋克风净值曲线
    fig = px.line(df_acc, x='time', y='total_assets', title="账户总资产变动曲线", template="plotly_dark")
    fig.update_traces(line_color='#00FFCC', line_width=2)
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("⏳ 资金流数据库尚在初始化或暂无数据...")

st.markdown("---")

# ==========================================
# 🧠 模块二：AI 脑电波与决策流
# ==========================================
col_left, col_right = st.columns([3, 2])

with col_left:
    st.header("🧠 AI 意识流截获 (Live Decisions)")
    if not df_ai.empty:
        for _, row in df_ai.head(5).iterrows():
            action = row['action']
            color = "🟢" if action == "BUY" else "🔴" if action == "SELL" else "⚪"
            with st.expander(f"{color} {row['created_at']} | 标的: {row['symbol']} | 动作: {action} (置信度: {row['confidence']}%)"):
                st.markdown("**💡 AI 潜意识思考逻辑：**")
                st.info(row['original_reasoning'])
                st.markdown("**🔬 触发时特征切片：**")
                st.json(row['market_context'])
    else:
        st.info("尚无 AI 决策记录。")

with col_right:
    st.header("⚔️ 物理世界成交账本 (Trade Ledger)")
    if not df_trades.empty:
        st.dataframe(
            df_trades[['created_at', 'symbol', 'action', 'price', 'qty', 'commission']],
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("尚无成交记录。")

# 底部自动刷新提示
st.caption(f"🔄 画面最后同步时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (系统每 5 秒自动探针数据库)")
