# 智能多维数据路由与退进策略 (Capability-Based Routing SOP)

## 1. 二维路由矩阵 (Routing Matrix)

系统不再盲目降级，而是基于**[标的区域]**与**[接口端点类型]**进行精准分发：

| 端点类型 (Endpoint) | US Stocks (美股) | Asia Stocks (A股/港股) | 适用场景 |
| :--- | :--- | :--- | :--- |
| **Quote (实时快照)** | FMP -> YFinance | AkShare -> YFinance | 高频轮询，Tick 驱动，实时信号 |
| **Historical (历史K线)** | Polygon -> AlphaVantage -> YFinance | AkShare -> YFinance | 收盘后批处理，计算均线/MACD |
| **Macro (宏观基本面)** | FRED | - | 每日一次，获取美债收益率、CPI |

## 2. 策略 A：持久化熔断

- 捕获 402/429 等权限频次错误。
- 熔断期 **24小时**，写入 `data/provider_state.json`。
- **YFinance 绝对兜底**：永不参与熔断机制。

## 3. 字段标准化

系统内置 `_extract_price` 映射器，兼容不同 Provider 对“现价”的不同定义（last_price/close/bid），确保输出的 `StockEntity` 格式统一。

## 4. 维护说明

若需提前解除熔断，请删除 `data/provider_state.json` 并重启。

## 5. 接口端点能力矩阵 (Endpoint Capability Matrix)

OpenBB 并非所有 Provider 都支持相同的 API 路径。

- **Quote 端点 (`equity.price.quote`)**：仅 `fmp`, `yfinance`, `intrinio` 支持。返回最新切片数据。
- **Historical 端点 (`equity.price.historical`)**：`polygon`, `alpha_vantage`, `nasdaq`, `akshare` 强制使用。系统会自动截取时间序列的最后一个元素 (`results[-1]`) 作为当前最新价格。
*注：系统底层的 `fetch_details` 已实现智能分流，开发者在外部调用时无需关心端点差异。*
