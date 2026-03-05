# 量化特征工程与因子库架构设计 (Feature & Factor Architecture)

## 1. 架构愿景：为什么 AI 需要特征工程？

大语言模型（LLM）具备极强的常识推理、情感分析和逻辑判断能力，但极其不擅长执行精确的数学计算（如序列求均值、标准差）。
如果直接将原始的 Tick 价格流（如 [150.0, 152.5, 155.8]）喂给 AI，会导致其产生计算幻觉并拒绝做出交易决策。
核心理念：让 Python 负责枯燥的数学计算与状态记忆，让 AI 专门负责模糊推理与决策拍板。

## 2. 核心模块解耦设计本系统采用**“状态与计算彻底分离（State-Logic Separation）”**的设计模式，分为两个核心组件：

### 2.1 因子公式库 (FactorLib - 炼金炉)

#### 定位：一个绝对纯净的、无状态的（Stateless）数学公式集合。

#### 特性：全部使用 @staticmethod，输入 List[float]，输出 float。内部没有任何副作用，非常容易进行单元测试。

#### 主要因子族：

趋势因子 (Trend)：SMA (简单移动平均)、EMA (指数移动平均)。
动量因子 (Momentum)：ROC (价格变化率/涨跌幅)。
波动率因子 (Volatility)：StdDev (标准差)、ATR (真实波幅)。
量价因子 (Volume/Liquidity)：Volume_Ratio (成交量激增率)。

### 2.2 特征状态机 (FeatureEngine - 记忆库)

#### 定位：维护系统运行时的时序状态，为每个监控标的（Symbol）管理独立的滑动窗口。
#### 特性：
使用高性能的 collections.deque 实现定长队列（如 maxlen=20），确保入队出队的 $O(1)$ 极速性能。
接收实时的 StockEntity（Tick 或 Bar）。
驱动 FactorLib 进行计算，并将结果组装成对 LLM 友好的上下文大礼包（Dict / JSON）。

## 3. 核心数据流转图 (Data Flow)

```Plaintext
[行情源 Provider] --TickEvent--> [事件总线 EventBus] 
                                      |
                                      v
                             [AI Agent Strategy]
                                      |
1. 传入原始实体: StockEntity(price=155.8, vol=12000)
                                      |
                                      v
[Feature Engine] 
  ├─ 压入队列: price_history.append(155.8)
  ├─ 挤出旧值: (保持窗口长度为 N)
  └─ 提取序列: [150.0, 152.5, 155.8]
                                      |
2. 调度计算引擎
                                      v
[Factor Lib] 
  ├─ calc_sma([150.0...]) -> 152.76
  ├─ calc_momentum([...]) -> +3.86%
  └─ calc_vol_ratio([..]) -> 2.4x (放量)
                                      |
3. 组装 LLM 上下文特征包
                                      v
[AI Agent Strategy] <--- features_dict ---
                                      |
4. 渲染 Prompt 模板并请求大模型
                                      v
[DeepSeek / LLM API] -> 输出决策: {"action": "BUY", "confidence": 95}
```

## 4. 接口契约规范 (Protocols)

### FactorLib 规范

所有的因子计算函数必须处理异常值（如除数为零、数据长度不足），确保系统不会因为极端行情崩溃。
```Python
@staticmethod
def calc_something(data: List[float], period: int) -> float:
    if len(data) < 2: return 0.0 # 长度防御
    # ... 计算逻辑 ...
```

### 提示词语义转换 (Prompt Semantics)

在 FeatureEngine 的输出阶段，尽量将冰冷的数值转换为带有正负号和明确单位的字符串格式，以贴合大模型语料习惯：
❌ 差的特征："mom": 0.038
✅ 好的特征："momentum_3_period": "+3.80%"
✅ 好的特征："volume_surge": "2.40x (High)"

## 5. 未来演进路线 (Roadmap)

1、多时间级别支持 (Multi-Timeframe)：在 FeatureEngine 内部引入 K 线聚合逻辑（Tick -> 1Min Bar -> 5Min Bar），让 AI 既能看清短线博弈，又能把握长线趋势。
2、截面特征支持 (Cross-Sectional)：引入大盘指数特征（如把 SPY 或 QQQ 的涨跌幅作为环境特征传入），实现“大盘暴跌时，个股涨幅再好也拒绝买入”的高级风控。