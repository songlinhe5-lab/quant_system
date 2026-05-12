# ADR: Phase 5 - Microsoft Qlib & LLM 异构双脑融合量化架构终极方案

**文档版本**: v6.0 (Merged Qlib Integration Blueprint & Dynamic Decision Pool Strategy)
**系统定位**: 工业级分布式混合量化交易引擎 (深度学习 + 大语言模型)
**目标受众**: 个人量化开发者 (Solo Quant Developer)

## 1. 背景与动机 (Background & Motivation)

随着系统向“全球化拓展与截面多因子”阶段演进，单纯依赖传统技术指标与大模型（LLM）的裸逻辑推理，面临以下三大痛点：
1. **高维特征瓶颈**：LLM 无法高效处理海量截面因子（如 WorldQuant 101, Alpha158 等）的高维张量运算。
2. **Context Token 成本高昂**：直接将全市场 500+ 只股票的情报喂给 LLM 会导致严重的幻觉（Hallucination）并产生高昂的 API 账单。
3. **系统并发阻塞风险**：如果在单台 VPS 上同时运行 Qlib 的矩阵运算（如 LightGBM 推理）和现有的高频异步事件总线（EventBus），极易导致 Asyncio Event Loop 阻塞，引发网络熔断和实盘滑点。

**Microsoft Qlib** 强大的“离线计算与模型预测能力”天然契合上述痛点。本方案旨在设计一套分布式的双轨架构，将 Qlib 与 LLM 完美融合。

---

## 2. 全局架构决断：分布式微服务 (Architecture Decision)

系统将放弃“全栈同服”模式，严格遵循 **读写分离与算力解耦**，构建分布式微服务物理拓扑：

1. **算力层 / 数据层 (Mac mini)**: 闲置 M 系芯片负责重度的数据清洗（ETL）、转换为 Qlib `.bin` 格式、滚动截面因子计算（Alpha158）以及模型（LightGBM）训练与预测。
2. **逻辑层 / 接口层 (Linux VPS)**: 维持极轻量的异步事件循环。利用 FastAPI 接收跨端信号，构建【动态决策池】，仅调用 LLM 对极少数高潜标的进行逻辑推理与风控一票否决。

```mermaid
graph TD
    subgraph "🧠 Mac mini (算力枢纽: 离线特征与模型推理)"
        A1[Database/CSV] -->|scripts/dump_to_qlib.py| A2[Qlib .bin Data]
        A2 --> A3[DataHandler & ExpressionOps]
        A3 -->|Feature Engineering| A4[Alpha158/360 Dataset]
        A4 --> A5[Offline Inference: LightGBM / ALSTM]
        A5 --> A6[Top-K 截断过滤 (Oracle Score)]
    end

    subgraph "🌉 跨端数据桥接 (Data Pump)"
        A6 -->|JSON + HTTP POST (鉴权)| B1[FastAPI Signal Gateway]
    end

    subgraph "⚡ Linux VPS (交易中枢: 在线实时执行)"
        B1 --> B2[(SQLite: qlib_daily_alpha)]
        B3[底层数据库: account_positions] -->|持仓底仓>0| B2
        B2 -->|UNION 去重联合| B4{动态决策池 Dynamic Pool}
        B4 -->|输送 5~8 只标的| B5[AI Agent Swarm 双轨政审]
        B5 -->|买入 / 一票否决清仓| B6[Risk Manager & SOR 引擎]
        B6 --> B7[Futu / Broker]
    end
```

---

## 3. 核心工作流：动态决策池机制 (Dynamic Decision Pool)

为了将 Qlib 的“广度（全市场选股）”与 LLM 的“深度（逻辑与情绪解析）”结合，且极致压缩 API 成本，系统实施 **“动态决策池 + 漏斗降维”** 策略：

### Step 1: 离线基础数据转换 (Data Adapter)
开发 `scripts/dump_to_qlib.py` 增量同步脚本。每日收盘后，校验 Yahoo Finance / Futu 的日线数据，将其映射为 Qlib 的标准格式并更新至 `~/.qlib/qlib_data/my_market`。若数据缺失则触发指数退避重试，绝不在残缺数据上执行推理。

### Step 2: Qlib 进攻端海选 (The Oracle)
Mac mini 在后台调用 Qlib 计算最新的 Alpha158 截面因子，输入 LightGBM 获得次日上涨先验概率 (Alpha Score)。通过 Python 脚本硬截断，**每天仅保留 Score 排名前 3** 的股票作为当日进攻标的。

### Step 3: 加密推送与池融合 (FastAPI Bridge & Pool Loading)
将 Top-3 信号通过带 Token 鉴权的 FastAPI 推送至 Linux VPS。VPS 在盘中将 **Qlib Top 3** 与 **当前真实持仓 (Position Qty > 0)** 进行 `UNION` 去重合并，构成今日的【动态决策池】。一旦某股票被止损清仓，物理底仓变为 0，次日将自动跌出决策池。

### Step 4: LLM 攻防双轨政审 (The Veto Power)
Agent Swarm 仅针对决策池内的少数股票进行高强度政审：
* **对于未持仓的 Top 3 (进攻)**: 审查新闻情绪，若无黑天鹅且情绪向好，加注 Qlib 的 Score，批准买入。
* **对于已持仓标的 (防守)**: 紧盯负面新闻与 RAG 历史教训，若发现暴雷迹象，直接行使一票否决权（Veto），强制清仓。

---

## 4. 核心代码范式 (Code Paradigm)

以下展示部署在 **Linux VPS** 上的核心网关逻辑。通过 SQLite 联查，极低开销实现【动态决策池】的自动装载。

### 4.1 FastAPI 鉴权数据泵 (Data Pump Gateway)
```python
from fastapi import FastAPI, Header, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import List
import logging

logger = logging.getLogger("DataPump")
app = FastAPI(title="Quant Empire Internal Bridge")
INTERNAL_SECRET_TOKEN = "QE_SECURE_TOKEN_2026_X9A8B"

class QlibSignal(BaseModel):
    symbol: str = Field(..., description="股票代码, 如 US.AAPL")
    ai_score: float = Field(..., ge=0.0, le=1.0, description="Qlib 预测胜率")
    trade_date: str = Field(..., description="交易日, 格式 YYYY-MM-DD")

async def verify_token(x_internal_token: str = Header(...)):
    if x_internal_token != INTERNAL_SECRET_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")
    return x_internal_token

@app.post("/api/v1/qlib/push_signals")
async def receive_qlib_signals(signals: List[QlibSignal], token: str = Depends(verify_token)):
    # 接收来自 Mac mini 的 Top3 信号并执行 upsert_qlib_signals 入库
    return {"status": "success", "count": len(signals)}
```

### 4.2 动态决策池装载引擎 (Dynamic Pool Loader)
```python
async def build_dynamic_decision_pool(self, target_trade_date: str, acc_id: str) -> list:
    """
    核心逻辑：通过 UNION 操作将“进攻信号 (Top 3)”与“防守目标 (现有持仓)”完美融合。
    """
    sql = """
        SELECT symbol, ai_score AS qlib_score, 'NEW_SIGNAL' AS pool_type 
        FROM qlib_daily_alpha 
        WHERE trade_date = ? 
        
        UNION
        
        SELECT symbol, 0.0 AS qlib_score, 'EXISTING_POSITION' AS pool_type 
        FROM account_positions 
        WHERE acc_id = ? AND abs(qty) > 0
    """
    import aiosqlite
    async with aiosqlite.connect(self.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(sql, (target_trade_date, acc_id)) as cursor:
            rows = await cursor.fetchall()
            
            decision_pool = {}
            for row in rows:
                sym = row['symbol']
                # 优先保留高分特征
                if sym not in decision_pool or row['qlib_score'] > decision_pool[sym]['qlib_score']:
                    decision_pool[sym] = dict(row)
                    
            return list(decision_pool.values())
```

---

## 5. 综合运维与 FinOps (Tokenomics) 算力成本评估

本架构的核心优势在于：用几乎免费的本地算力替代了昂贵的云端 API 开销，彻底消除了由于直接喂给 LLM 海量候选股票而造成的成本黑洞。

* **硬件零成本增加**：Mac mini 作为既有沉没资产，承担了所有密集的矩阵运算；Linux VPS 维持现有极轻量的异步网关架构。
* **LLM API 消耗极致压缩**：
  * 传统模式（全市场直接分析）：每月需数十至数百美元。
  * **动态决策池模式**：Qlib Top 3 + 历史持仓 (约 5 只) = **最大 8 只/天** 放入 LLM 推理。
  * 若采用 `Gemini-1.5-Flash` (单价约 $0.075 / 1M Tokens)：
    * 单日处理 8 只标的，含新闻与特征，预估约 12,000 Tokens。
    * **单日推理开销 < $0.0012**。即使引入频繁防守刷新，月结 API 账单亦可稳压在 **$0.1 以内**。

---

## 6. 实施演进路径 (Roadmap)

* **Phase 1: 环境与数据管线通透 (Mac mini 侧)**
  * 完成 `scripts/dump_to_qlib.py` 增量转 `bin` 脚本开发。
  * 跑通基于 Alpha158 因子集的 LightGBM 离线训练，确认信息比率 (IR) > 1.0 的有效参数配置。
* **Phase 2: 跨端桥接与联调 (Bridge Setup)**
  * 部署 FastAPI 服务在 VPS，并实现内网穿透 / IP 白名单。
  * Mac mini 侧通过定时任务 (Cron/APScheduler) 测试向云端推流。
* **Phase 3: 双脑共振实盘融合 (Online Fusion)**
  * 核心交易引擎集成 `build_dynamic_decision_pool`。
  * 修改 AI 探员的 Prompt 模板，在向探员提供行情信息时附带上 Qlib 的 `Alpha Score` 先验指标。