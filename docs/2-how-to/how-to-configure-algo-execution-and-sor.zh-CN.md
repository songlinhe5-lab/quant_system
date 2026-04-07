# ⚡ 如何配置算法执行与智能订单路由 (SOR)

对于大型机构订单，发送单个巨额市价单会导致严重的滑点。本指南解释如何配置算法执行引擎来拆分订单。

## 1. 算法执行引擎

算法执行引擎 (`AlgoExecutionEngine`, `src/plugins/execution/algo_execution_engine.py`) 会拦截大型的 `OrderRequestEvent`，并将其拆分为较小的子订单。

## 2. 支持的算法

- **TWAP (时间加权平均价格):** 在指定的时间窗口内均匀地拆分订单。
- **Iceberg (冰山单):** 提交订单的可见小部分，同时将剩余部分隐藏，不显示在公共订单簿中。

## 3. 配置

更新你的执行设置以定义算法交易的阈值。

```yaml
execution:
  algo_engine:
    enabled: true
    twap_threshold_shares: 5000     # 如果订单 > 5000 股，则使用 TWAP
    iceberg_threshold_usd: 100000   # 如果订单价值 > $100,000，则使用 Iceberg
    default_slice_duration: 300     # TWAP 切片的默认时长为 5 分钟
```

## 4. 智能订单路由 (SOR)

如果有多个券商连接可用，SOR (`src/plugins/execution/smart_order_router.py`) 会决定将子订单发送到*哪里*，以优化最低费用或最佳执行价格。