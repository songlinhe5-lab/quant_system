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
from contextlib import closing

# ==========================================
# ⚙️ 全局配置
# ==========================================
st.set_page_config(page_title="Quant Empire | 深度视觉指挥室", page_icon="🌌", layout="wide")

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
            data['memory'] = pd.read_sql_query("SELECT * FROM ai_decision_memory ORDER BY created_at DESC", conn)
            data['accounts'] = pd.read_sql_query("SELECT * FROM broker_accounts", conn)
            data['telemetry'] = pd.read_sql_query("SELECT * FROM system_telemetry ORDER BY timestamp ASC", conn)
    except Exception as e:
        st.error(f"数据库读取崩溃: {e}")
    return data

# ==========================================
# 🎨 渲染主界面 (HUD)
# ==========================================
st.title("🌌 QUANT EMPIRE | 深度量化指标大盘")
st.markdown("---")

db_data = load_all_data()
df_hist = db_data.get('history', pd.DataFrame())
df_trades = db_data.get('trades', pd.DataFrame())
df_ai = db_data.get('memory', pd.DataFrame())
df_sys = db_data.get('telemetry', pd.DataFrame())

# ------------------------------------------
# 📊 模块 1：绝对净值与水下回撤图 (Underwater Chart)
# ------------------------------------------
st.subheader("📈 资产配置与风险度量 (Risk & Drawdown)")

if not df_hist.empty:
    # 聚合总资产
    df_agg = df_hist.groupby('timestamp')['total_assets'].sum().reset_index()
    df_agg['datetime'] = pd.to_datetime(df_agg['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    # 计算历史最高点 (High Water Mark) 和 水下回撤 (Drawdown)
    df_agg['HWM'] = df_agg['total_assets'].cummax()
    df_agg['Drawdown'] = (df_agg['total_assets'] - df_agg['HWM']) / df_agg['HWM'] * 100
    
    current_assets = df_agg['total_assets'].iloc[-1]
    max_dd = df_agg['Drawdown'].min()
    
    # 顶层核心 KPI
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("GLOBAL AUM (USD)", f"$ {current_assets:,.2f}")
    c2.metric("MAX DRAWDOWN", f"{max_dd:.2f}%", delta="风险熔断极值" if max_dd < -5.0 else "安全", delta_color="inverse")
    
    # 胜率与交易统计
    win_rate = 0.0
    if not df_trades.empty:
        # 简单估算：买入均价与当前现价/卖出价的差值 (由于没有完美的 FIFO 队列，此处做粗略展示)
        buy_trades = df_trades[df_trades['action'] == 'BUY']
        sell_trades = df_trades[df_trades['action'] == 'SELL']
        c3.metric("TOTAL TRADES", f"{len(df_trades)} 笔", f"买: {len(buy_trades)} | 卖: {len(sell_trades)}")
        
    c4.metric("SYSTEM UPTIME", "🟢 ONLINE", "稳定运行中")

    # 双轴图表：上方净值，下方回撤面积图
    fig_nav = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.05, row_heights=[0.7, 0.3])
    
    # 主图：净值与 HWM
    fig_nav.add_trace(go.Scatter(x=df_agg['datetime'], y=df_agg['total_assets'], name='Total Assets', line=dict(color='#2962FF', width=2)), row=1, col=1)
    fig_nav.add_trace(go.Scatter(x=df_agg['datetime'], y=df_agg['HWM'], name='High Water Mark', line=dict(color='#E11D48', width=1, dash='dash')), row=1, col=1)
    
    # 副图：水下回撤图
    fig_nav.add_trace(go.Scatter(x=df_agg['datetime'], y=df_agg['Drawdown'], name='Drawdown (%)', fill='tozeroy', line=dict(color='#EF4444', width=1)), row=2, col=1)
    
    fig_nav.update_layout(height=500, margin=dict(l=0, r=0, t=10, b=0), showlegend=False)
    fig_nav.update_yaxes(title_text="Total Assets ($)", row=1, col=1)
    fig_nav.update_yaxes(title_text="Drawdown (%)", range=[min(-5, max_dd*1.1), 0], row=2, col=1)
    
    st.plotly_chart(fig_nav, use_container_width=True)

# ------------------------------------------
# 🧠 模块 2：AI 意识流散点图 (AI Confidence Matrix)
# ------------------------------------------
st.markdown("---")
st.subheader("🧠 硅谷内阁决策基阵 (AI Swarm Decision Matrix)")

if not df_ai.empty:
    df_ai['datetime'] = pd.to_datetime(df_ai['created_at']).dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    # AI 决策散点图：置信度 vs 决策方向
    # 过滤出 BUY 和 SELL 信号，HOLD 不显示在散点中以免重叠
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
            # 决策行为饼图
            action_counts = df_ai['action'].value_counts().reset_index()
            action_counts.columns = ['Action', 'Count']
            fig_pie = px.pie(action_counts, values='Count', names='Action', hole=0.4, 
                             color='Action', color_discrete_map={"BUY": "#10B981", "SELL": "#EF4444", "HOLD": "#9CA3AF"},
                             title="AI 意图极性分布")
            fig_pie.update_layout(height=400)
            st.plotly_chart(fig_pie, use_container_width=True)
            
    # 展示最近的 5 条决策流
    st.markdown("**🗯️ 最近 5 次硅谷专家决策日志：**")
    for _, row in df_ai.head(5).iterrows():
        color = "🟢" if row['action'] == 'BUY' else "🔴" if row['action'] == 'SELL' else "⚪"
        st.markdown(f"""
        <div style='background: var(--secondary-background-color); padding: 10px; border-radius: 5px; margin-bottom: 8px; border-left: 3px solid {"#10B981" if row['action']=="BUY" else "#EF4444" if row['action']=="SELL" else "#9CA3AF"};'>
            <strong>{color} [{row['symbol']}] {row['action']} (置信度: {row['confidence']}%)</strong> <span style='color:gray; font-size:0.8em;'>| {row['datetime'].strftime('%Y-%m-%d %H:%M:%S')}</span><br>
            <span style='font-family: monospace; font-size: 0.9em;'>{row['original_reasoning']}</span>
        </div>
        """, unsafe_allow_html=True)

# ------------------------------------------
# 🖥️ 模块 3：系统物理引擎遥测 (Telemetry)
# ------------------------------------------
st.markdown("---")
st.subheader("🖥️ 底层物理网关遥测 (System Observability)")

if not df_sys.empty:
    df_sys['datetime'] = pd.to_datetime(df_sys['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    fig_sys = make_subplots(rows=1, cols=3, subplot_titles=("<b>CPU/RAM 负载 (%)</b>", "<b>API 网络滑点 (ms)</b>", "<b>EventBus 总线积压</b>"))
    
    # CPU & RAM
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['cpu_usage'], name='CPU', line=dict(color='#3B82F6')), row=1, col=1)
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['ram_usage'], name='RAM', line=dict(color='#8B5CF6')), row=1, col=1)
    
    # Latency
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['api_latency'] * 1000, name='Latency', fill='tozeroy', line=dict(color='#10B981')), row=1, col=2)
    
    # Queue
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['event_queue_size'], name='Queue Size', fill='tozeroy', line=dict(color='#F59E0B')), row=1, col=3)
    
    fig_sys.update_layout(height=350, margin=dict(l=0, r=0, t=30, b=0), showlegend=False)
    fig_sys.update_yaxes(range=[0, 100], row=1, col=1)
    fig_sys.update_yaxes(rangemode="tozero", row=1, col=2)
    fig_sys.update_yaxes(rangemode="tozero", row=1, col=3)
    
    st.plotly_chart(fig_sys, use_container_width=True)