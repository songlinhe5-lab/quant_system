# 📈 如何添加自定义 Alpha 因子

特征引擎（Feature Engine，例如 `src/plugins/execution/feature_engine.py`）负责在 AI 做出决策之前计算技术指标和量化因子。

## 1. 因子处理流水线

当市场数据到达时，它会被转换为 DataFrame。系统随后会应用一系列向量化操作。

## 2. 编写自定义因子

找到因子库（例如，`test_factor_lib.py` 定义了测试，实际代码在 src 目录中）。你可以使用 `pandas`、`numpy` 或 `ta-lib` 等库。

```python
import pandas as pd
import numpy as np

def calculate_custom_momentum(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """
    计算自定义动量分数：(Close - Close[period]) / Close[period] * Volatility
    """
    roc = df['close'].pct_change(periods=period)
    volatility = df['close'].rolling(window=period).std()
    
    # 归一化或组合
    custom_score = roc / (volatility + 1e-9) 
    return custom_score
```

## 3. 将因子注入到上下文中

确保你的新因子被添加到 `PreFlightContext.features` 字典中，以便：
1. AI Agent 可以在其提示词中读取它。
2. 合规引擎 (`ComplianceRuleEngine`) 可以使用它进行物理规则拦截。