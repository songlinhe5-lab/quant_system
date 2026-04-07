# ⚡ 事件总线模型字典 (Event Bus Models)

本系统采用全异步的事件驱动架构（EDA）。所有组件之间的通信必须通过发布 (Publish) 和订阅 (Subscribe) `BaseEvent` 的派生类来完成。

此字典定义了系统流转中最核心的契约模型 (位于 `src/core/models.py`)。

## 1. 基础事件 (`BaseEvent`)

所有事件的祖先类，强制注入追踪溯源信息：
*   `event_id`: 自动生成的全局唯一哈希，用于全链路追踪。
*   `timestamp`: 事件产生的 Unix 时间戳。
*   `source_plugin`: 发出该事件的插件名称。

## 2. 行情与决策管线 (Market & Decision)

### `TickEvent`
*   **触发时机：** `DataProvider` 或 `Broker` 收到最新的逐笔行情或快照。
*   **核心载荷：** `StockEntity` 实体（包含 `symbol`, `price`, `volume`, `timestamp`）。

### `SignalEvent`
*   **触发时机：** 策略层 (`AIStrategy`) 完成思考，下达交易建议。
*   **核心载荷：**
    *   `action`: `ActionType.BUY` 或 `SELL`
    *   `suggested_quantity`: 建议数量
    *   `confidence_score`: AI 的决策信心值
    *   `rationale`: 具体的推理逻辑文本

## 3. 交易执行管线 (Execution)

### `OrderEvent`
*   **触发时机：** `RiskPipeline` (风控引擎) 审核 `SignalEvent` 通过后，将其转化为正式的报单请求。
*   **核心载荷：**
    *   `signal_id`: 绑定的决策源 ID
    *   `quantity`: 风控修正后的最终获批量
    *   `order_type`: `MARKET`, `LIMIT` 等
    *   `algo_name`: 需要使用的拆单算法 (如 `TWAP`, `ICEBERG`)

### `RoutedOrderEvent`
*   **触发时机：** `SmartOrderRouter` (SOR) 处理 `OrderEvent` 后，明确了具体的执行通道和券商。
*   **说明：** 底层券商执行器（如 `FutuBroker`）仅消费此类事件。

## 4. 交割与反馈管线 (Settlement)

### `OrderUpdateEvent`
*   **触发时机：** 券商推送订单状态变更 (如 PENDING -> SUBMITTED -> PARTIAL)。
*   **核心载荷：** `OrderState` 状态机枚举，`filled_quantity`。

### `FillEvent`
*   **触发时机：** 订单发生真实的物理成交（部分或全部）。
*   **核心载荷：**
    *   `filled_quantity`: 本次成交数量
    *   `filled_price`: 本次成交均价
    *   `commission`: 扣除的物理手续费
*   **作用：** 触发 `PortfolioService` 刷新内存账本，并触发 `DynamicRiskManager` 挂载追踪止损。

## 5. AI RAG 记忆管线

### `AIDecisionEvent`
*   **触发时机：** 决策瞬间由策略发出。
*   **核心载荷：** 包含了当时的特征快照 (`features_json`) 和 AI 推理原声 (`original_reasoning`)，专门用于落盘到海马体数据库，供收盘后进行 RAG 反思与训练。