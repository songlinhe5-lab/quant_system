# 📡 How to Add New Data Providers

The system uses a routing architecture (`DATA_PROVIDER_ROUTING`) to fetch historical bars, fundamental data, and real-time streams from various sources (Akshare, Finnhub, CCXT, etc.).

## 1. Implementing `IDataProvider`

Create a new client in `src/plugins/clients/` or `src/plugins/providers/` that implements the standard interface.

```python
from src.plugins.domain_ports import IDataProvider

class CustomCryptoProvider(IDataProvider):
    async def get_historical_klines(self, symbol: str, timeframe: str, limit: int):
        # Fetch from Binance/Bybit API
        pass
        
    async def get_realtime_quote(self, symbol: str):
        # Fetch Level 1 snapshot
        pass
```

## 2. Configuring the Router

Update the data provider routing configuration to tell the system *which* provider handles *which* type of assets.

```yaml
data_routing:
  equities_us: "finnhub"
  equities_cn: "akshare"
  crypto: "custom_crypto_provider" # Point to your new provider
```

## 3. WebSocket Streaming (Optional)

If your provider supports real-time streams, ensure it converts incoming ticks into `TickEvent` objects and publishes them to the Event Bus for the `DynamicRiskManager` to process.
