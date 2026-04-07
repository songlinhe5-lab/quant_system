# 📡 如何添加新的数据提供商

系统使用路由架构（`DATA_PROVIDER_ROUTING`）从各种数据源（如 Akshare、Finnhub、CCXT 等）获取历史 K 线、基本面数据和实时数据流。

## 1. 实现 `IDataProvider` 接口

在 `src/plugins/clients/` 或 `src/plugins/providers/` 中创建一个新的客户端，实现标准接口。

```python
from src.plugins.domain_ports import IDataProvider

class CustomCryptoProvider(IDataProvider):
    async def get_historical_klines(self, symbol: str, timeframe: str, limit: int):
        # 从 Binance/Bybit API 获取数据
        pass
        
    async def get_realtime_quote(self, symbol: str):
        # 获取 Level 1 快照
        pass
```

## 2. 配置路由器

更新数据提供商路由配置，告诉系统*哪个*提供商处理*哪种*类型的资产。

```yaml
data_routing:
  equities_us: "finnhub"
  equities_cn: "akshare"
  crypto: "custom_crypto_provider" # 指向你的新提供商
```

## 3. WebSocket 数据流 (可选)

如果你的提供商支持实时数据流，请确保它将传入的 Tick 数据转换为 `TickEvent` 对象，并发布到事件总线 (Event Bus)，以供动态风控管家 (`DynamicRiskManager`) 处理。