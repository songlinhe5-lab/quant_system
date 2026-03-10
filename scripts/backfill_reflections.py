import asyncio
from datetime import datetime
from pathlib import Path
import sqlite3
import aiohttp
import json
import numpy as np
import os
from dotenv import load_dotenv
import pandas as pd

# 1. 加载 .env 文件中的环境变量
load_dotenv(override=True)

# 2. 从环境变量中安全提取 API Key
API_KEY = os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise ValueError("🚨 致命错误: 未在 .env 文件中找到 GEMINI_API_KEY！")

# 3. 升级为最新的轻量级高频模型
MODEL_NAME = "gemini-3.1-flash-lite-preview"
EMBED_MODEL = "gemini-embedding-001"  # 向量模型保持不变 (3072维)

# 🌟 无论你在哪个目录下执行脚本，都能精准锁定数据库位置
# 假设 backfill_reflections.py 放在 quant_system 根目录下
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.path.join(PROJECT_ROOT, "data", "quant_system.db")

# 配置文件路径
STATS_FILE = os.path.join(PROJECT_ROOT, "logs", "gemini_usage_stats.csv")

# 2. 计价配置 (以 Gemini 1.5 Pro 为例，单位: USD/1M tokens)
# 注意：如果使用 Flash 模型，价格会低很多，请根据实际模型调整
PRICING = {
    "gemini-3.1-pro-preview": {"input": 2.00, "output": 12.00},
    "gemini-3.1-flash-lite-preview": {"input": 0.25, "output": 1.50},
    "gemini-3-flash-preview": {"input": 0.50, "output": 3.00},
    "gemini-embedding-001": {"input": 0.15, "output": 0.40},
}

def log_api_usage(model_name, prompt_tokens, candidate_tokens=0):
    """记录 API 消耗并计算成本"""
    now = datetime.now()
    rates = PRICING.get(model_name, {"input": 0, "output": 0})
    cost = (prompt_tokens / 1_000_000 * rates["input"]) + \
           (candidate_tokens / 1_000_000 * rates["output"])
    
    data = {
        "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        "date": now.strftime("%Y-%m-%d"),
        "month": now.strftime("%Y-%m"),
        "model": model_name,
        "p_tokens": prompt_tokens,
        "c_tokens": candidate_tokens,
        "cost_usd": round(cost, 6)
    }
    
    df = pd.DataFrame([data])
    df.to_csv(STATS_FILE, mode='a', index=False, header=not Path(STATS_FILE).exists())

def log_usage(model_name, prompt_tokens, candidate_tokens):
    """记录单次请求的 Token 消耗并计算成本"""
    now = datetime.now()
    
    # 计算成本
    rates = PRICING.get(model_name, PRICING["gemini-1.5-pro"])
    cost = (prompt_tokens / 1_000_000 * rates["input"]) + \
           (candidate_tokens / 1_000_000 * rates["output"])
    
    new_data = {
        "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        "date": now.strftime("%Y-%m-%d"),
        "month": now.strftime("%Y-%m"),
        "model": model_name,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": candidate_tokens,
        "total_tokens": prompt_tokens + candidate_tokens,
        "cost_usd": round(cost, 6)
    }
    
    # 写入 CSV (如果不存在则创建)
    df = pd.DataFrame([new_data])
    df.to_csv(STATS_FILE, mode='a', index=False, header=not Path(STATS_FILE).exists())

def get_summary():
    """生成日度和月度统计报表"""
    if not Path(STATS_FILE).exists():
        return "暂无统计数据"
    
    df = pd.read_csv(STATS_FILE)
    
    # 按日汇总
    daily = df.groupby('date').agg({
        'total_tokens': 'sum',
        'cost_usd': 'sum'
    }).tail(7) # 展示最近7天
    
    # 按月汇总
    monthly = df.groupby('month').agg({
        'total_tokens': 'sum',
        'cost_usd': 'sum'
    })
    
    return daily, monthly

async def _generate_reflection(session: aiohttp.ClientSession, action, symbol, reasoning, context, pnl_pct):
    outcome = "PROFITABLE" if pnl_pct > 0 else ("LOSS-MAKING" if pnl_pct < 0 else "NEUTRAL")
    prompt = f"""
    You are a highly critical Quantitative Trading Evaluator. Review this decision:
    - Asset: {symbol}
    - Action: {action}
    - PnL: {pnl_pct:+.2f}% ({outcome})
    - Context: {context}
    - Reasoning: "{reasoning}"
    
    Task:
    1. Critically analyze the logic. EVEN IF PnL is 0.0% (Neutral), you MUST evaluate if the reasoning was theoretically sound based on the context.
    2. Extract a concise, universal trading rule/lesson (max 20 words). NEVER output "No lesson".
    
    Output STRICTLY valid JSON with EXACTLY these two keys:
    {{"critique": "<analysis>", "lesson": "<rule>"}}
    """
    
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent?key={API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }
    
    # 🌟 开启无限重试模式：遇到 429 就死等，绝不退缩
    while True:
        try:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                data = await resp.json()
                if 'candidates' in data:
                    # 🌟 新增：捕获 Token 消耗
                    usage = data.get('usageMetadata', {})
                    log_api_usage(
                        MODEL_NAME, 
                        usage.get('promptTokenCount', 0), 
                        usage.get('candidatesTokenCount', 0)
                    )
                    
                    text_res = data['candidates'][0]['content']['parts'][0]['text']
                    result = json.loads(text_res)
                    critique = result.get("critique", result.get("Critique", "No critique"))
                    lesson = result.get("lesson", result.get("Lesson", "No lesson"))
                    return critique, lesson
                elif 'error' in data and data['error'].get('code') == 429:
                    print(f"      ⏳ [文字生成] API 额度枯竭 (429)，进入深度冥想 60 秒...")
                    await asyncio.sleep(60) # 直接睡一分钟，等 Token 桶加满
                    continue
                else:
                    print(f"      ❌ API 致命错误: {data}")
                    return None, None
        except Exception as e:
            print(f"      ⚠️ 网络异常: {e}，10秒后重试...")
            await asyncio.sleep(10)

async def _generate_embedding(session: aiohttp.ClientSession, text: str):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBED_MODEL}:embedContent?key={API_KEY}"
    payload = {
        "model": f"models/{EMBED_MODEL}",
        "content": {"parts": [{"text": text}]}
    }
    
    while True:
        try:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json()
                if 'embedding' in data and 'values' in data['embedding']:
                    # 🌟 新增：Embedding 消耗记录 (通常只有 input tokens)
                    # 注意：部分 API 可能在 embedContent 响应中不返回 usageMetadata
                    # 我们可以手动估算：1 token 约等于 4 字符
                    log_api_usage(EMBED_MODEL, len(text) // 4, 0)
                    
                    vector = data['embedding']['values']
                    return np.array(vector, dtype=np.float32).tobytes()
                elif 'error' in data and data['error'].get('code') == 429:
                    print(f"      ⏳ [向量生成] API 额度枯竭 (429)，进入深度冥想 60 秒...")
                    await asyncio.sleep(60)
                    continue
                else:
                    print(f"      ❌ 向量 API 致命错误: {data}")
                    return None
        except Exception as e:
            print(f"      ⚠️ 网络异常: {e}，10秒后重试...")
            await asyncio.sleep(10)

async def backfill():
    print("🚀 启动历史决策回填作业...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT id, symbol, action, market_context, original_reasoning 
        FROM ai_decision_memory 
        WHERE post_reflection IS NULL OR lesson_extracted = 'No lesson'
    """)
    rows = cursor.fetchall()
    print(f"🔍 找到 {len(rows)} 条未复盘记录。")
    
    if not rows:
        print("✅ 无需回填。")
        return

    async with aiohttp.ClientSession() as session:
        for idx, row in enumerate(rows):
            db_id, symbol, action, context_str, reasoning = row
            print(f"[{idx+1}/{len(rows)}] 正在让大模型反思 {symbol} 的 {action} 决策...")
            
            # 假定历史记录 PnL 我们先计为 0.0 (因为当时没有记录收盘价)
            pnl_pct = 0.0 
            
            try:
                # 1. 文本反思
                critique, lesson = await _generate_reflection(session, action, symbol, reasoning, context_str, pnl_pct)
                
                # 🛡️ 拦截器：如果反思失败或又是复读机，直接跳过不存库！
                if not lesson or lesson == "No lesson" or lesson == "Max Retries Reached":
                    print(f"   ⚠️ 提取出的教训无效 ({lesson})，放弃落盘，留作后续处理。")
                    continue
                
                # 2. 向量化
                vector_blob = await _generate_embedding(session, lesson)
                if not vector_blob:
                    print("   ⚠️ 向量生成失败，放弃落盘。")
                    continue
                
                # 3. 写入数据库
                cursor.execute("""
                    UPDATE ai_decision_memory 
                    SET pnl_percentage = ?, post_reflection = ?, lesson_extracted = ?, lesson_embedding = ?
                    WHERE id = ?
                """, (pnl_pct, critique, lesson, vector_blob, db_id))
                conn.commit()
                print(f"   ✅ 完成！提取教训: {lesson}")
                
                # 🛡️ 【核心修改】：精准卡秒，贴地飞行
                # 每处理一条记录耗费约 1~2 秒，再加上 9 秒休眠 = 约 10.5 秒/条
                # 这样一分钟刚好处理 5~6 条 (消耗 10~12 次请求)，完美低于 15 RPM 红线！
                await asyncio.sleep(9)
                
            except Exception as e:
                print(f"   ❌ 第 {db_id} 条处理失败: {e}")
                await asyncio.sleep(15)

    conn.close()
    print_billing_report()
    # --- 新增：统计报表功能 ---
def print_billing_report():
    if not Path(STATS_FILE).exists(): return
    df = pd.read_csv(STATS_FILE)
    
    print("\n" + "="*30)
    print("💰 账单汇总报告")
    print("="*30)
    
    # 按月统计
    monthly = df.groupby('month')['cost_usd'].sum()
    print("\n📅 月度支出 (USD):")
    print(monthly.to_string())
    
    # 按日统计 (最近7天)
    daily = df.groupby('date')['cost_usd'].sum().tail(7)
    print("\n📆 近期每日支出 (USD):")
    print(daily.to_string())
    print("="*30 + "\n")
    print("🎉 所有历史记录复盘完成！数据库已更新。")

if __name__ == "__main__":
    asyncio.run(backfill())