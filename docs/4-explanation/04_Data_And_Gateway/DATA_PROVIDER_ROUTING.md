# 数据供应商路由策略 (Data Provider Routing Strategy)

系统的数据网关采用基于能力的路由策略，以确保数据请求的稳定、高效和低成本。该策略取代了简单的线性降级，而是根据 **[标的资产区域]** 与 **[数据接口类型]** 两个维度，通过路由矩阵进行智能分发。

## 1. 二维路由矩阵 (Routing Matrix)

| 接口类型 (Endpoint) | US Stocks (美股) | Asia Stocks (A股/港股) | 核心场景 |
| :--- | :--- | :--- | :--- |
| **Quote (实时快照)** | FMP -> YFinance | AkShare -> YFinance | 高频轮询, Tick 驱动, 实时信号生成 |
| **Historical (历史K线)** | Polygon -> AlphaVantage -> YFinance | AkShare -> YFinance | 盘后批量任务, 计算技术指标 (均线/MACD) |
| **Macro (宏观基本面)** | FRED | - | 每日例行任务, 获取宏观经济数据 (美债收益率, CPI) |

## 2. 策略A: 持久化熔断 (Persistent Circuit Breaking)

- 当系统捕获到特定错误（如 `402 Payment Required`, `429 Too Many Requests`）时，会触发对该数据供应商对应接口的熔断。
- **熔断周期**: 24小时。熔断状态被记录在 `data/provider_state.json` 文件中，实现持久化。
- **最终兜底**: `YFinance` 是系统的最终备用选项，它永远不会被熔断，以保证基础数据服务的可用性。

## 3. 字段标准化 (Field Normalization)

为兼容不同 Provider 对同一数据字段的命名差异（例如，当前价格可能表示为 `last_price`, `close`, 或 `bid`），系统内置了一个 `_extract_price` 映射器。该机制确保无论底层数据源如何，最终输出到系统的 `StockEntity` 实体都具有统一、标准的字段格式。

## 4. 维护说明

在特殊情况下，若需手动重置熔断状态，可删除 `data/provider_state.json` 文件后重启系统。

## 5. 接口能力矩阵 (Endpoint Capability Matrix)

系统所集成的 OpenBB Provider 并非都支持所有的数据接口。底层的 `fetch_details` 函数已封装了智能分流逻辑，外部调用者无需关心具体的端点差异。

- **Quote Endpoint (`equity.price.quote`)**:
    - **支持者**: `fmp`, `yfinance`, `intrinio`
    - **特点**: 返回最新的市场快照数据。
- **Historical Endpoint (`equity.price.historical`)**:
    - **支持者**: `polygon`, `alpha_vantage`, `nasdaq`, `akshare`
    - **特点**: 系统会获取时间序列数据，并自动选取最后一个元素 (`results[-1]`) 作为当前最新价格。
