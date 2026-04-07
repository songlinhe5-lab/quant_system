# 📈 How to Add Custom Alpha Factors

The Feature Engine (`src/plugins/execution/feature_engine.py` or similar) is responsible for calculating technical indicators and quantitative factors before the AI makes a decision.

## 1. The Factor Processing Pipeline

When market data arrives, it is converted into a DataFrame. The system then applies a series of vector vectorized operations.

## 2. Writing a Custom Factor

Locate the factor library (e.g., `test_factor_lib.py` defines tests, the actual code is in the src directory). You can use libraries like `pandas`, `numpy`, or `ta-lib`.

```python
import pandas as pd
import numpy as np

def calculate_custom_momentum(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """
    Calculates a custom momentum score: (Close - Close[period]) / Close[period] * Volatility
    """
    roc = df['close'].pct_change(periods=period)
    volatility = df['close'].rolling(window=period).std()
    
    # Normalize or combine
    custom_score = roc / (volatility + 1e-9) 
    return custom_score
```

## 3. Injecting Factors into the Context

Ensure your new factor is added to the `PreFlightContext.features` dictionary so that:
1. The AI Agent can read it in its prompt.
2. The `ComplianceRuleEngine` can use it for physical rule blocking.
