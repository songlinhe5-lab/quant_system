# 🧠 How to Configure AI Agent Personas

This guide covers how to customize the AI Agent Swarm, including switching LLM providers (Gemini, DeepSeek) and modifying agent personas (System Prompts).

## 1. Switching LLM Providers

The system supports multiple LLM backends via the `src/core/llm/` module. To switch providers, update your main configuration file (e.g., `config.yaml` or `.env` settings).

```yaml
llm:
  provider: "gemini" # Options: gemini, deepseek
  model_name: "gemini-2.5-pro"
  temperature: 0.2
```

## 2. Modifying Agent Personas

Each agent (Researcher, Risk Manager, Executioner) has a specific System Prompt that defines its behavior and constraints.

Locate the agent definition in `src/plugins/ai_agents/`.

```python
SYSTEM_PROMPT = """
You are the Chief Risk Officer (CRO) of a quantitative hedge fund.
Your ONLY goal is capital preservation.
Rules:
1. Always prioritize trailing stop losses.
2. Reject any trade with a Risk/Reward ratio < 2.0.
"""
```

Adjust the prompt to fit your trading style. A lower `temperature` (e.g., 0.1 - 0.3) is recommended for trading decisions to ensure deterministic and logical outputs.

## 3. Tuning Generation Parameters

Parameters like `max_tokens`, `temperature`, and `top_p` can be adjusted in the provider configuration to balance creativity vs. strict adherence to rules.
