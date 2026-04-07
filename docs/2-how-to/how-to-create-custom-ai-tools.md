# 🛠️ How to Create Custom AI Tools

This guide explains how to extend the capabilities of the AI Agent Swarm by creating and registering custom atomic tools.

## 1. Understanding Atomic Tools

In this system, AI tools are Python functions decorated with specific metadata. The AI Agent uses these tools to interact with external APIs, database, or mathematical models.

## 2. Writing a Custom Tool

Create a new file in `src/plugins/tools/` or add to an existing tool collection.

```python
from src.core.agentic_tools import tool
import requests

@tool(
    name="get_crypto_fear_and_greed_index",
    description="Fetches the current Crypto Fear & Greed Index to gauge market sentiment."
)
def get_crypto_fear_and_greed_index() -> str:
    """
    Returns the current sentiment (e.g., 'Extreme Fear', 'Greed') and the value (0-100).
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

## 3. Registering the Tool

Ensure your tool is loaded into the agent's toolbox. In your agent configuration or initialization code (e.g., inside `src/plugins/ai_agents/`), import and register the tool so the LLM provider can bind it.

```python
from src.plugins.tools.your_custom_tools import get_crypto_fear_and_greed_index

# Example registration
agent.register_tool(get_crypto_fear_and_greed_index)
```

## 4. Testing

Write a test in `tests/test_alternative_tools.py` to ensure the function works independently before letting the AI use it.
