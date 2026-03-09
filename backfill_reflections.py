import asyncio
import sqlite3
import aiohttp
import json
import numpy as np

# 请填入你在 config.yaml 里的配置
API_KEY = "AIzaSyDj4Hwj0wEtAweKxWWdfmUpGh6pGmfjesk"
MODEL_NAME = "gemini-2.5-flash"
EMBED_MODEL = "gemini-embedding-001"

DB_PATH = "data/quant_system.db"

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
                
                # 🛡️ 极度重要：加大休眠时间。Gemini 免费版 15 RPM，一轮循环消耗 2 次 API。
                # 意味着 1 分钟最多跑 7 轮。60秒 / 7 = 8.5 秒。我们休眠 15 秒绝对安全。
                await asyncio.sleep(15)
                
            except Exception as e:
                print(f"   ❌ 第 {db_id} 条处理失败: {e}")
                await asyncio.sleep(30)

    conn.close()
    print("🎉 所有历史记录复盘完成！数据库已更新。")

if __name__ == "__main__":
    asyncio.run(backfill())