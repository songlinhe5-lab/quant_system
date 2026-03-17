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
            data['funds'] = pd.read_sql_query("SELECT * FROM account_funds", conn)
            data['telemetry'] = pd.read_sql_query("SELECT * FROM system_telemetry ORDER BY timestamp ASC", conn)
            data['news'] = pd.read_sql_query("SELECT * FROM market_news ORDER BY published_ts DESC LIMIT 50", conn)
            
            # 🌟 新增：全量统计 AI 调用次数用于 Token 费用估算
            ai_calls = pd.read_sql_query("SELECT COUNT(*) as cnt FROM ai_decision_memory", conn).iloc[0]['cnt']
            news_calls = pd.read_sql_query("SELECT COUNT(*) as cnt FROM market_news", conn).iloc[0]['cnt']
            data['ai_usage'] = {'deepseek': int(ai_calls), 'gemini': int(news_calls)}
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
df_news = db_data.get('news', pd.DataFrame())
df_accounts = db_data.get('accounts', pd.DataFrame())
df_funds = db_data.get('funds', pd.DataFrame())

# ------------------------------------------
# 📊 模块 1：绝对净值与水下回撤图 (Underwater Chart)
# ------------------------------------------
st.subheader("📈 资产配置与风险度量 (Risk & Drawdown)")

if not df_hist.empty:
    # 🌟 核心修复：透视表 + 向前填充 (解决多账户时间戳异步导致的断层式虚假暴跌)
    # 将 account_id 拆为多列，时间错位时自动使用该账户的上一帧余额，随后按行求和
    df_pivot = df_hist.pivot_table(index='timestamp', columns='account_id', values='total_assets')
    df_pivot = df_pivot.ffill().fillna(0) # 填充异步时间差
    
    df_agg = pd.DataFrame({'total_assets': df_pivot.sum(axis=1)}).reset_index()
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
        
    uptime_str = "🟢 ONLINE"
    if not df_sys.empty and 'uptime_sec' in df_sys.columns:
        uptime_sec = df_sys['uptime_sec'].iloc[-1]
        if uptime_sec > 0:
            days, remainder = divmod(uptime_sec, 86400)
            hours, _ = divmod(remainder, 3600)
            uptime_str = f"🟢 运行 {int(days)}天 {int(hours)}时"
    c4.metric("SYSTEM UPTIME", uptime_str, "稳定运行中")
    
    # ------------------------------------------
    # 🏦 模块 1.5：子账户资金矩阵 (Account Matrix)
    # ------------------------------------------
    if not df_accounts.empty and not df_funds.empty:
        st.markdown("##### 🏦 子账户资金矩阵 (Account Matrix)")
        # 关联 broker_accounts 与 account_funds
        df_acc_info = pd.merge(df_accounts, df_funds, on='acc_id', how='inner')
        
        # 动态创建等宽列
        cols = st.columns(len(df_acc_info))
        # 🌟 修复点：利用 enumerate 拿到严格的整数索引 i，完美匹配 cols 的索引要求
        for i, (idx, row) in enumerate(df_acc_info.iterrows()):
            with cols[i]:
                # 🌟 修复：左对齐消除 Markdown 缩进带来的代码块转义陷阱
                st.markdown(f"""
<div style='background: var(--secondary-background-color); padding: 15px; border-radius: 8px; border-top: 4px solid #8B5CF6; box-shadow: 0 2px 5px rgba(0,0,0,0.05); margin-bottom: 15px;'>
    <div style='margin-bottom: 5px;'>
        <strong style='font-size: 1.1em;'>{row.get('security_firm', 'Broker')}</strong> | <span style='color: gray;'>{row['acc_id']}</span>
    </div>
    <div style='font-size: 0.85em; color: gray; margin-bottom: 10px;'>
        环境: {row.get('trd_env', 'N/A')} | 币种: {row.get('currency', 'USD')}
    </div>
    <div style='font-size: 0.95em; line-height: 1.6;'>
        总资产: <b>{row.get('total_assets', 0.0):,.2f}</b><br>
        可用现金: <b style='color: #10B981;'>{row.get('cash', 0.0):,.2f}</b><br>
        持仓市值: <b>{row.get('market_val', 0.0):,.2f}</b><br>
        冻结资金: <b style='color: #EF4444;'>{row.get('frozen_cash', 0.0):,.2f}</b>
    </div>
</div>
""", unsafe_allow_html=True)

    fig_nav = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.05, row_heights=[0.7, 0.3])
    
    fig_nav.add_trace(go.Scatter(x=df_agg['datetime'], y=df_agg['total_assets'], name='Total Assets', line=dict(color='#2962FF', width=2)), row=1, col=1)
    fig_nav.add_trace(go.Scatter(x=df_agg['datetime'], y=df_agg['HWM'], name='High Water Mark', line=dict(color='#E11D48', width=1, dash='dash')), row=1, col=1)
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
            
    st.markdown("**🗯️ 最近 5 次硅谷专家决策日志：**")
    for _, row in df_ai.head(5).iterrows():
        color = "🟢" if row['action'] == 'BUY' else "🔴" if row['action'] == 'SELL' else "⚪"
        
        reason_en = str(row.get('original_reasoning', '')).strip()
        reason_zh = str(row.get('translated_reasoning', '')).strip()
        
        # 🌟 修复：使用 var(--text-color) 搭配不透明度，使其中英文文本在 Light 和 Dark 模式下均能完美自适应
        if pd.notna(reason_zh) and reason_zh and reason_zh != "None":
            reason_html = (
                f"<div style='font-family: monospace; font-size: 0.9em; margin-bottom: 6px; color: var(--text-color); opacity: 0.75; line-height: 1.4;'>🇺🇸 {reason_en}</div>\n"
                f"<div style='font-size: 0.95em; color: var(--text-color); opacity: 0.95; border-top: 1px dashed rgba(128,128,128,0.4); padding-top: 6px; line-height: 1.5;'>🇨🇳 {reason_zh}</div>"
            )
        else:
            reason_html = f"<div style='font-family: monospace; font-size: 0.9em; color: var(--text-color); opacity: 0.75; line-height: 1.4;'>{reason_en}</div>"

        bg_color = "#10B981" if row['action']=="BUY" else "#EF4444" if row['action']=="SELL" else "#9CA3AF"

        # 🌟 修复：左对齐消除 Markdown 缩进陷阱，确保 HTML 标签被浏览器解析而不是被当成代码块打印
        st.markdown(f"""
        <div style='background: var(--secondary-background-color); padding: 12px; border-radius: 6px; margin-bottom: 10px; border-left: 3px solid {"#10B981" if row['action']=="BUY" else "#EF4444" if row['action']=="SELL" else "#9CA3AF"}; box-shadow: 0 2px 5px rgba(0,0,0,0.05);'>
            <div style='margin-bottom: 6px;'>
                <strong style='font-size: 1.05em;'>{color} [{row['symbol']}] {row['action']} (置信度: {row['confidence']}%)</strong> 
                <span style='color:gray; font-size:0.85em; float:right;'>{row['datetime'].strftime('%Y-%m-%d %H:%M:%S')}</span>
            </div>
            {reason_html}
        </div>
        """, unsafe_allow_html=True)

# ------------------------------------------
# 🖥️ 模块 3：系统物理引擎遥测 (Telemetry)
# ------------------------------------------
st.markdown("---")
st.subheader("🖥️ 底层物理网关遥测 (System Observability)")

if not df_sys.empty:
    df_sys['datetime'] = pd.to_datetime(df_sys['timestamp'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    # 🌟 核心修复：消除因为新增字段带来的历史空值断层
    for col in ['disk_usage', 'active_tasks', 'uptime_sec']:
        if col in df_sys.columns:
            # 使用向后填充 bfill 铺平旧数据的空缺，确保折线连续
            df_sys[col] = df_sys[col].bfill().fillna(0)
    
    fig_sys = make_subplots(rows=1, cols=3, subplot_titles=("<b>资源负载 (%)</b>", "<b>API 网络滑点 (ms)</b>", "<b>E事件队列与线程</b>"))
    
    # CPU & RAM & Disk
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['cpu_usage'], name='CPU', line=dict(color='#3B82F6')), row=1, col=1)
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['ram_usage'], name='RAM', line=dict(color='#8B5CF6')), row=1, col=1)
    if 'disk_usage' in df_sys.columns:
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['disk_usage'], name='Disk', line=dict(color='#EF4444', dash='dot')), row=1, col=1)
    
    # Latency
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['api_latency'] * 1000, name='Latency', fill='tozeroy', line=dict(color='#10B981')), row=1, col=2)
    
    # Queue & Tasks
    fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['event_queue_size'], name='Queue Size', fill='tozeroy', line=dict(color='#F59E0B')), row=1, col=3)
    if 'active_tasks' in df_sys.columns:
        fig_sys.add_trace(go.Scatter(x=df_sys['datetime'], y=df_sys['active_tasks'], name='Active Tasks', line=dict(color='#EC4899')), row=1, col=3)
    
    # 🌟 优化视觉：开启 Legend 并置于顶部，不再瞎猜哪条线是谁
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
st.subheader("📰 全域双语情报流 (Global News Feed)")

if not df_news.empty:
    df_news['datetime'] = pd.to_datetime(df_news['published_ts'], unit='s').dt.tz_localize('UTC').dt.tz_convert('Asia/Shanghai')
    
    # 🌟 创建一个固定高度的可滚动容器，防止新闻太多无限拉长页面
    news_container = st.container(height=400)
    
    for _, row in df_news.iterrows():
        pub_time = row['datetime'].strftime('%Y-%m-%d %H:%M')
        symbol = row['symbol']
        source = row['source']
        
        # 优先展示翻译后的标题与内容，若无则回退到原文
        title = row.get('translated_title') if pd.notna(row.get('translated_title')) and row.get('translated_title') else row.get('title', '')
        content = row.get('translated_content') if pd.notna(row.get('translated_content')) and row.get('translated_content') else row.get('content', '')
        
        # 使用自适应亮暗色系的极客风卡片渲染情报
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
    st.info("📡 暂无最新市场情报。")
    
# ------------------------------------------
# 🤖 模块 5：AI 算力与 Token 消耗估算 (AI Cost Estimation)
# ------------------------------------------
st.markdown("---")
st.subheader("🤖 AI 算力与 Token 消耗估算 (Token & Cost Est.)")

ai_usage = db_data.get('ai_usage', {'deepseek': 0, 'gemini': 0})
ds_calls = ai_usage.get('deepseek', 0)
gemini_calls = ai_usage.get('gemini', 0)

# 💡 估算基准与定价 (基于 1M Tokens)
DS_IN_PER_CALL = 3500   
DS_OUT_PER_CALL_BASE = 300   # 原生 JSON 推理输出
DS_OUT_PER_CALL_TRANS = 200  # 🌟 顺手翻译 (translated_reasoning) 带来的额外输出 Token
DS_IN_PRICE = 0.14      
DS_OUT_PRICE = 0.28     

GEM_IN_PER_CALL = 600   
GEM_OUT_PER_CALL = 400  
GEM_IN_PRICE = 0.075    
GEM_OUT_PRICE = 0.30    

# DeepSeek 费用拆解：推理 vs 翻译
ds_in_tokens = ds_calls * DS_IN_PER_CALL
ds_out_tokens_base = ds_calls * DS_OUT_PER_CALL_BASE
ds_out_tokens_trans = ds_calls * DS_OUT_PER_CALL_TRANS

ds_cost_base = (ds_in_tokens / 1e6 * DS_IN_PRICE) + (ds_out_tokens_base / 1e6 * DS_OUT_PRICE)
ds_cost_trans = (ds_out_tokens_trans / 1e6 * DS_OUT_PRICE) # 翻译无额外输入成本，仅增加输出成本
ds_total_cost = ds_cost_base + ds_cost_trans

# Gemini 费用
gem_in_tokens = gemini_calls * GEM_IN_PER_CALL
gem_out_tokens = gemini_calls * GEM_OUT_PER_CALL
gem_cost = (gem_in_tokens / 1e6 * GEM_IN_PRICE) + (gem_out_tokens / 1e6 * GEM_OUT_PRICE)

total_cost = ds_total_cost + gem_cost
total_tokens = ds_in_tokens + ds_out_tokens_base + ds_out_tokens_trans + gem_in_tokens + gem_out_tokens

t1, t2, t3, t4 = st.columns(4)
t1.metric("TOTAL AI CALLS", f"{ds_calls + gemini_calls} 次", "DeepSeek + Gemini")
t2.metric("TOTAL TOKENS (Est.)", f"{total_tokens / 1000:.1f} k", "Input + Output")
t3.metric("TOTAL API COST", f"$ {total_cost:.4f}", "预估总费用 (USD)", delta_color="inverse")
t4.metric("DEEPSEEK COST", f"$ {ds_total_cost:.4f}", f"{ds_calls} 次内阁会议", delta_color="inverse")

st.markdown("##### 🔌 各渠道算力与费用明细")
cost_data = [
    {
        "驱动引擎 (Provider)": "🧠 DeepSeek-Chat (决策大脑-核心推理)", 
        "调用总次数": ds_calls, 
        "输入 Tokens (Est.)": f"{ds_in_tokens:,}", 
        "输出 Tokens (Est.)": f"{ds_out_tokens_base:,}", 
        "预估账单 (USD)": f"${ds_cost_base:.4f}"
    },
    {
        "驱动引擎 (Provider)": "🧠 DeepSeek-Chat (决策大脑-双语翻译)", 
        "调用总次数": ds_calls, 
        "输入 Tokens (Est.)": "0 (随同推理输入)", 
        "输出 Tokens (Est.)": f"{ds_out_tokens_trans:,}", 
        "预估账单 (USD)": f"${ds_cost_trans:.4f}"
    },
    {
        "驱动引擎 (Provider)": "⚡ Gemini-1.5-Flash (情报翻译)", 
        "调用总次数": gemini_calls, 
        "输入 Tokens (Est.)": f"{gem_in_tokens:,}", 
        "输出 Tokens (Est.)": f"{gem_out_tokens:,}", 
        "预估账单 (USD)": f"${gem_cost:.4f}"
    }
]
st.dataframe(pd.DataFrame(cost_data), use_container_width=True, hide_index=True)