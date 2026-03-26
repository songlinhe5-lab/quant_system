import argparse
import asyncio
from datetime import datetime
from pathlib import Path
import aiohttp
import json
import numpy as np
import os
import time
from dotenv import load_dotenv
import aiosqlite

# 1. 加载 .env 文件中的环境变量
load_dotenv(override=True)

# 2. 从环境变量中安全提取 API Key
API_KEY = os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise ValueError("🚨 致命错误: 未在 .env 文件中找到 GEMINI_API_KEY！")

# 3. 指定使用的轻量级高频模型与向量模型
MODEL_NAME = "gemini-3.1-flash-lite-preview"
EMBED_MODEL = "gemini-embedding-001"

# 🌟 精准锁定数据库位置 (兼容根目录或 scripts 目录下执行)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.path.join(PROJECT_ROOT, "data", "quant_system.db")
if not os.path.exists(DB_PATH):
    DB_PATH = os.path.join(os.getcwd(), "data", "quant_system.db")

async def _log_api_usage(db: aiosqlite.Connection, model_name: str, prompt_tokens: int, candidate_tokens: int = 0):
    """🌟 核心升级：将 API 消耗直接记录到全域数据库的物理账本中 (ai_token_ledger)"""
    try:
        await db.execute("""
            INSERT INTO ai_token_ledger 
            (timestamp, source_plugin, model_name, prompt_tokens, completion_tokens, total_tokens)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            time.time(), 
            "OfflineReflectionEngine", # 标记调用来源为离线反思引擎
            model_name, 
            prompt_tokens, 
            candidate_tokens, 
            prompt_tokens + candidate_tokens
        ))
        await db.commit()
    except Exception as e:
        print(f"⚠️ 无法写入 Token 账本: {e}")

async def _generate_reflection(session: aiohttp.ClientSession, db: aiosqlite.Connection, action: str, symbol: str, reasoning: str, features_json: str, pnl_pct: float, max_retries: int = 3):
    """向大模型发起反思，提取交易规则 (Lesson)"""
    outcome = "PROFITABLE" if pnl_pct > 0 else ("LOSS-MAKING" if pnl_pct < 0 else "NEUTRAL")
    prompt = f"""
    You are a highly critical Quantitative Trading Evaluator. Review this decision:
    - Asset: {symbol}
    - Action: {action}
    - PnL: {pnl_pct:+.2f}% ({outcome})
    - Market Features: {features_json}
    - Original Reasoning: "{reasoning}"
    
    Task:
    1. Critically analyze the logic. EVEN IF PnL is 0.0% (Neutral), you MUST evaluate if the reasoning was theoretically sound based on the context.
    2. Extract a concise, universal trading rule/lesson (max 30 words). NEVER output "No lesson".
    
    CRITICAL REQUIREMENT:
    Your entire analysis and the extracted lesson MUST be written in fluent, professional Chinese (简体中文).
    
    Output STRICTLY valid JSON with EXACTLY these two keys:
    {{"critique": "<用中文深度的专业批判分析>", "lesson": "<用中文总结的简练交易教训>"}}
    """
    
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent?key={API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }
    
    for attempt in range(max_retries):
        try:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                data = await resp.json()
                if 'candidates' in data:
                    usage = data.get('usageMetadata', {})
                    # 🌟 记账
                    await _log_api_usage(
                        db, MODEL_NAME, 
                        usage.get('promptTokenCount', 0), 
                        usage.get('candidatesTokenCount', 0)
                    )
                    
                    text_res = data['candidates'][0]['content']['parts'][0]['text']
                    result = json.loads(text_res)
                    critique = result.get("critique", result.get("Critique", "No critique"))
                    lesson = result.get("lesson", result.get("Lesson", "No lesson"))
                    return critique, lesson
                    
                elif 'error' in data and data['error'].get('code') == 429:
                    wait_time = 60 * (attempt + 1)
                    print(f"      ⏳ [文字生成] API 额度枯竭 (429)，进入深度冥想 {wait_time} 秒 (重试 {attempt+1}/{max_retries})...")
                    await asyncio.sleep(wait_time)
                else:
                    print(f"      ❌ API 致命错误: {data}")
                    return None, None
        except Exception as e:
            print(f"      ⚠️ 网络异常: {e}，10秒后重试...")
            await asyncio.sleep(10)
            
    print("      ❌ [文字生成] 达到最大重试次数，放弃本次生成。")
    return None, None

async def _generate_embedding(session: aiohttp.ClientSession, db: aiosqlite.Connection, text: str, max_retries: int = 3):
    """将反思得出的 Lesson 转换为高维向量 Blob"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBED_MODEL}:embedContent?key={API_KEY}"
    payload = {
        "model": f"models/{EMBED_MODEL}",
        "content": {"parts": [{"text": text}]}
    }
    
    for attempt in range(max_retries):
        try:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json()
                if 'embedding' in data and 'values' in data['embedding']:
                    # 🌟 向量模型计费：以字符量粗略估算 input tokens，输出记 0
                    approx_tokens = len(text) // 4
                    await _log_api_usage(db, EMBED_MODEL, approx_tokens, 0)
                    
                    vector = data['embedding']['values']
                    return np.array(vector, dtype=np.float32).tobytes()
                    
                elif 'error' in data and data['error'].get('code') == 429:
                    wait_time = 60 * (attempt + 1)
                    print(f"      ⏳ [向量生成] API 额度枯竭 (429)，进入深度冥想 {wait_time} 秒 (重试 {attempt+1}/{max_retries})...")
                    await asyncio.sleep(wait_time)
                else:
                    print(f"      ❌ 向量 API 致命错误: {data}")
                    return None
        except Exception as e:
            print(f"      ⚠️ 网络异常: {e}，10秒后重试...")
            await asyncio.sleep(10)
            
    print("      ❌ [向量生成] 达到最大重试次数，放弃本次生成。")
    return None

async def backfill(target_market: str):
    print(f"🚀 启动 [{target_market}] 战区历史决策回填作业...")
    
    # 💡 滴流阀门基准间隔：8.5秒 (防封杀)。
    BASE_DELAY = 8.5

    # 🌟 采用 aiosqlite 进行全异步查写
    async with aiosqlite.connect(DB_PATH, timeout=15.0) as db:
        # 🌟 核心修复：自动检查并挂载缺失的 RAG 记忆字段
        try:
            await db.execute("ALTER TABLE ai_decision_memory ADD COLUMN post_reflection TEXT")
            await db.execute("ALTER TABLE ai_decision_memory ADD COLUMN lesson_extracted TEXT")
            await db.execute("ALTER TABLE ai_decision_memory ADD COLUMN lesson_embedding BLOB")
            await db.commit()
            print("✅ 数据库热升级完成：已自动挂载 RAG 反思向量字段！")
        except Exception:
            # 忽略已经存在的报错
            pass

        # 🌟 核心拦截升级：
        # 1. post_reflection IS NULL: 尚未复盘
        # 2. pnl_percentage IS NOT NULL: 必须有盈亏数据
        # 3. ABS(pnl_percentage) > 0.00001: 排除默认的 0.0 或未波动的死单
        # 4. executed_order_id IS NOT NULL: 确保该决策真的产生了物理成交，而不是被风控拦截的幻觉
        query = """
            SELECT event_id, symbol, action, features_json, original_reasoning, pnl_percentage 
            FROM ai_decision_memory 
            WHERE (post_reflection IS NULL OR lesson_extracted = 'No lesson')
            AND pnl_percentage IS NOT NULL
            AND ABS(pnl_percentage) > 0.00001
            AND executed_order_id IS NOT NULL
        """
        params = ()
        
        if target_market != "ALL":
            query += " AND symbol LIKE ?"
            params = (f"{target_market}.%",)
            
        async with db.execute(query, params) as cursor:
            rows = list(await cursor.fetchall())
            
        print(f"🔍 找到 {len(rows)} 条未复盘的 [{target_market}] 记录。")
        
        if not rows:
            print("✅ 该战区当前无待反思数据。")
            return

        async with aiohttp.ClientSession() as session:
            for idx, row in enumerate(rows):
                # 提取时也使用 event_id
                event_id, symbol, action, features_json, reasoning, db_pnl_pct = row
                print(f"[{idx+1}/{len(rows)}] 正在让大模型反思 {symbol} 的 {action} 决策...")
                
                # 如果库中没有结算盈亏（如仍未执行），默认记为 0.0 中性评价
                pnl_pct = float(db_pnl_pct) if db_pnl_pct is not None else 0.0 
                
                try:
                    # 1. 文本反思
                    critique, lesson = await _generate_reflection(session, db, action, symbol, reasoning, features_json, pnl_pct)
                    
                    if not lesson or lesson == "No lesson":
                        print(f"   ⚠️ 提取出的教训无效，放弃落盘，留作后续处理。")
                        continue
                    
                    # 2. 向量化
                    vector_blob = await _generate_embedding(session, db, lesson)
                    if not vector_blob:
                        print("   ⚠️ 向量生成失败，放弃落盘。")
                        continue
                    
                    # 3. 只有两者都成功，才执行数据库写入
                    # 🌟 更新处同步使用 event_id 匹配
                    await db.execute("""
                        UPDATE ai_decision_memory 
                        SET post_reflection = ?, lesson_extracted = ?, lesson_embedding = ?
                        WHERE event_id = ?
                    """, (critique, lesson, vector_blob, event_id))
                    await db.commit()
                    
                    print(f"   ✅ 完成！提取教训: {lesson}")
                    
                except Exception as e:
                    print(f"   ❌ 第 {event_id} 条处理失败: {e}")
                finally:
                    # 🛡️ 【核心滴流控制】保护额度
                    await asyncio.sleep(BASE_DELAY)
                    
    print("\n🎉 所有历史记录复盘完成！数据库与物理账单已同步更新，请前往 Dashboard 查阅。")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Cyber-WallStreet 跨时区反思引擎")
    parser.add_argument(
        "--market", 
        type=str, 
        required=True, 
        choices=["HK", "US", "ALL"], 
        help="指定要执行反思的市场战区 (HK: 港股, US: 美股, ALL: 全部)"
    )
    args = parser.parse_args()

    asyncio.run(backfill(args.market))