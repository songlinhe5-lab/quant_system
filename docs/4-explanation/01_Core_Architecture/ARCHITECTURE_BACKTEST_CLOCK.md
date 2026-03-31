# 全局时钟与事件驱动回测架构 (Backtest Engine & Clock Architecture)

## 1. 核心痛点：为什么要接管时间？

在实盘模式下，系统的驱动力是**“物理时间（Wall Clock）”**。`RealTimeClock` 会每隔 15 秒（`asyncio.sleep(15)`）唤醒数据源去拉取最新的 Tick。

但在回测历史数据（如 2025 年的 CSV 数据）时，如果系统依然依赖物理时间，会产生两个致命问题：
1.  **未来函数 (Look-ahead Bias)**：如果 AI 或风控插件内部调用了原生的 `datetime.now()`，它们会获取到 2026 年的当前时间，从而产生逻辑错乱。
2.  **效率极低 (Low Efficiency)**：我们不可能在回测时真的去等 15 秒才处理下一个 Tick，1 年的数据会跑整整 1 年。

**解决方案**：时间劫持 (Time Hijacking) 与事件驱动 (Event-Driven)。

## 2. 全局时钟接口契约 (The `IClock` Protocol)

系统中的任何组件（Provider、Strategy、Portfolio、Risk）严禁直接调用原生 `datetime.now()`。所有的当前时间获取，必须通过注入的 `IClock` 实例。

```python
# src/core/ports.py
class IClock(Protocol):
    @property
    def now(self) -> datetime:
        """全局统一的时间获取接口"""
        ...
        
    async def wait_next_tick(self):
        """阻塞直到下一个 Tick 周期到来"""
        ...
```

## 3. 双模式时钟实现

系统通过 `config.yaml` 动态挂载不同的时钟引擎，以实现不同场景下的时间控制。

| 特性 | `RealTimeClock` (实盘/模拟盘) | `SimulatedClock` (历史回测) |
| :--- | :--- | :--- |
| **时间来源 (`now`)** | 原生 `datetime.now()` | 当前处理的 CSV 数据行的 Timestamp |
| **推进机制** | 物理睡眠 `asyncio.sleep(poll_interval)` | 零等待 (Zero-wait)，上一个事件处理完毕后立刻推进 |
| **驱动主体** | 时钟驱动 Provider 去拉数据 | CSVProvider 读取数据后主动拨动时钟向前走 |
| **性能** | 1 步 / 15秒 | 取决于 CPU 算力 (可达 10,000+ 步/秒) |

## 4. 核心执行流转

```mermaid
graph TD
    subgraph 实盘模式 (RealTimeClock)
        A[RealTimeClock 真实等待15秒] --> B{Main Loop};
        B --> C[Provider 拉取最新行情];
        C --> D[发布 TickEvent (携带真实时间)];
    end

    subgraph 回测模式 (SimulatedClock)
        E[CSVProvider 读取一行历史数据] --> F{SimulatedClock.set_time()};
        F --> G[CSVProvider 发布 TickEvent (携带历史时间)];
    end

    D --> H[策略/风控等业务层];
    G --> H;
    H --> I{执行决策};
```

这种设计的精妙之处在于，你的 AI Agent、风控、资产包等核心业务层（`H`）完全感知不到自己是在模拟舱还是在真实的战场上，它们的逻辑是 100% 被复用的。

## 5. 待办事项 (TODOs)

为了完成这个闭环，我们需要在代码层面落实以下几步：

- [ ] **重构 `IClock` 协议**：确保系统所有底层插件都通过 `context.clock.now` 获取时间。
- [ ] **编写 `SimulatedClock` 类**：实现一个允许外部（Provider）拨动指针的虚拟时钟类。
- [ ] **升级 `CSVProvider`**：让它在读取每行数据时，主动调用 `clock.set_time(row.timestamp)`，然后瞬间 yield 数据，抛弃物理延迟。
- [ ] **修改 `main.py` 的主循环**：让系统能够感知 `clock_type`，如果是回测模式，则剥离 `poll_interval` 的限制，让引擎全速运转（Max-Speed 模式）。
