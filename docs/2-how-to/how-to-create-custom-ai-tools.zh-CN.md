# 🛠️ 如何创建自定义 AI 工具

本指南解释如何通过创建和注册自定义的原子工具来扩展 AI Agent 群组的能力。

## 1. 理解原子工具

在这个系统中，AI 工具是被特定元数据装饰的 Python 函数。AI Agent 使用这些工具与外部 API、数据库或数学模型进行交互。

## 2. 编写自定义工具

在 `src/plugins/tools/` 目录中创建一个新文件，或将代码添加到现有的工具集合中。

```python
from src.core.agentic_tools import tool
import requests

@tool(
    name="get_crypto_fear_and_greed_index",
    description="获取当前的加密货币恐慌与贪婪指数，以衡量市场情绪。"
)
def get_crypto_fear_and_greed_index() -> str:
    """
    返回当前情绪（如 'Extreme Fear', 'Greed'）和数值（0-100）。
    """
    try:
        response = requests.get("https://api.alternative.me/fng/")
        data = response.json()
        value = data['data'][0]['value']
        classification = data['data'][0]['value_classification']
        return f"Index Value: {value}, Sentiment: {classification}"
    except Exception as e:
        return f"Error fetching index: {e}"
```

## 3. 注册工具

确保你的工具被加载到 Agent 的工具箱中。在你的 Agent 配置或初始化代码中（例如在 `src/plugins/ai_agents/` 内），导入并注册该工具，以便 LLM 提供商可以绑定它。

```python
from src.plugins.tools.your_custom_tools import get_crypto_fear_and_greed_index

# 注册示例
agent.register_tool(get_crypto_fear_and_greed_index)
```

## 4. 测试

在允许 AI 使用之前，在 `tests/test_alternative_tools.py` 中编写测试，以确保该函数可以独立工作。