# 🧠 如何配置 AI Agent 人设

本指南介绍如何自定义 AI Agent 群组，包括切换大模型（LLM）提供商（如 Gemini、DeepSeek）以及修改 Agent 人设（System Prompts）。

## 1. 切换 LLM 提供商

系统通过 `src/core/llm/` 模块支持多个 LLM 后端。要切换提供商，请更新你的主配置文件（例如 `config.yaml` 或 `.env` 设置）。

```yaml
llm:
  provider: "gemini" # 选项: gemini, deepseek
  model_name: "gemini-2.5-pro"
  temperature: 0.2
```

## 2. 修改 Agent 人设

每个 Agent（研究员、风控官、执行官）都有一个特定的系统提示词（System Prompt），定义了它的行为和约束。

在 `src/plugins/ai_agents/` 中找到 Agent 定义。

```python
SYSTEM_PROMPT = """
你是一家量化对冲基金的首席风险官 (CRO)。
你的唯一目标是保住本金。
规则：
1. 始终优先考虑追踪止损。
2. 拒绝任何风险回报率 (Risk/Reward ratio) 小于 2.0 的交易。
"""
```

根据你的交易风格调整提示词。建议交易决策使用较低的 `temperature`（例如 0.1 - 0.3），以确保输出的确定性和逻辑性。

## 3. 调整生成参数

可以在提供商配置中调整 `max_tokens`、`temperature` 和 `top_p` 等参数，以平衡创造力和对规则的严格遵守。