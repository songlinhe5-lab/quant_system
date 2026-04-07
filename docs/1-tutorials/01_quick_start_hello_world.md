# 🚀 快速启动：你的第一次 AI 模拟交易

欢迎来到 Quant Empire 的世界！本教程将手把手带你完成环境配置，并运行系统内置的第一个 AI 纸面模拟交易（Paper Trading）策略。

## 1. 环境准备

系统要求 **Python 3.10** 或更高版本。强烈建议使用虚拟环境：

```bash
# 创建并激活虚拟环境
python3 -m venv .venv
source .venv/bin/activate  # Windows 用户使用: .venv\Scripts\activate

# 安装所有核心依赖
pip install -r requirements.txt
```

## 2. 配置环境变量 (API Keys)

系统依赖大语言模型 (LLM) 进行决策。你需要申请一个免费的 API Key（如 Google Gemini 或 DeepSeek）。

将项目根目录下的 `.env.example` 复制一份并重命名为 `.env`：

```bash
cp .env.example .env
```

打开 `.env` 文件，填入你的 API Key：
```env
# 例如使用 Gemini
GEMINI_API_KEY="AIzaSyYourSecretKeyHere..."
```

## 3. 调整配置为“模拟交易”模式

打开项目根目录的 `config.yaml`。为了安全起见，我们不希望系统一上来就连接真实的实盘券商（如 Futu）。

找到 `plugins` 部分，确保启用的是模拟券商（Mock Broker），并将时钟设置为实时时钟：

```yaml
system:
  clock: "RealtimeClock"  # 使用真实时间

plugins:
  brokers:
    - class: src.plugins.brokers.mock_broker.MockBroker  # 启用模拟券商
  strategies:
    - class: src.plugins.strategies.demo_ai_strategy.DemoAIStrategy  # 启用一个基础演示策略
```

## 4. 一键点火 🔥

现在，一切准备就绪！在终端中运行主程序：

```bash
python main.py --log-level INFO
```

你将会在控制台看到系统各层级（时钟、总线、大模型客户端、模拟券商）依次成功挂载的日志。当看到 `🟢 系统进入无限监听状态` 时，说明你的 AI 量化大脑已经开始运转，并在默默观察市场了！