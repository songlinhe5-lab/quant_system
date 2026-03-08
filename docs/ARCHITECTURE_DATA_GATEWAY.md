# 智能多维数据路由与退进策略架构设计 (Data Gateway Architecture)

## 1. 架构愿景 (Vision)

在量化系统中，数据源（Provider）的稳定性决定了 AI 决策的生死。本架构旨在构建一个配置驱动、资产感知、具备自愈能力的数据网关（Data Gateway）。
核心原则：券商直连（FutuOpenAPI）负责核心标的的毫秒级 L1/L2 实时推送，第三方数据源（OpenBB/YFinance）负责历史回测、全市场扫盘与极端情况下的降级兜底。

## 2. 核心路由配置蓝图 (config.yaml)

系统摒弃代码级硬编码，通过中心化的 YAML 配置定义“二维路由矩阵”（能力端点 x 资产类别）。网关将根据此配置动态寻址。

```YAML
# 核心数据网关路由配置 (Data Routing Strategy)
data_routing:
  # 场景 1：实时快照 (Quote/Tick) - 用于 AI 实时监控与信号触发
  quote:
    US_STOCK:  ["futu", "fmp", "yfinance"]         # 富途首选(WebSocket)，FMP备用(REST)，雅虎兜底
    HK_STOCK:  ["futu", "yfinance"]                # 港股富途绝对主力
    CN_STOCK:  ["futu", "akshare", "yfinance"]     # A股富途/AkShare双轨
    CRYPTO:    ["yfinance"]                        # 富途不支持币圈，直接路由至雅虎

  # 场景 2：历史数据 (Historical) - 用于计算长周期技术指标或 AI 盘后复盘
  historical:
    US_STOCK:  ["polygon", "alpha_vantage", "yfinance"] # 历史数据是 Polygon/AV 的强项
    CN_STOCK:  ["akshare", "yfinance"]
    
  # 场景 3：基础面与宏观 (Fundamental/Macro)
  macro:       ["fred", "yfinance"]                # 财报、美债收益率、CPI 等
```

## 3. 路由引擎四大核心机制 (Core Mechanisms)

### 3.1 资产嗅探与端点分发 (Asset Sniffing & Capability Dispatch)

网关接收到 Symbol 后，通过后缀探测（如 .SS, -USD）识别资产类别（Asset Class）。

根据调用者需要的是 quote (实时轮询) 还是 historical (批处理)，映射至对应的 Provider 栈。

### 3.2 动态连接数与额度管理 (Quota & Subscription Management)

富途订阅锁：券商 API 存在严格的订阅数量上限。系统会将 AI 当前持仓及最高优的 watch_list 注入 FutuOpenD 获取高速 WebSocket 推送。

REST 轮询外包：对于观察池中的边缘标的（Universe），剥离出券商网关，交由 OpenBB 通过 REST API 缓慢轮询，节约宝贵的券商通道连接数。

### 3.3 异步总线隔离与平滑降级 (Async Isolation & Graceful Degradation)

当富途本地网关（FutuOpenD）意外崩溃，或网络抖动导致 WebSocket 断开时，系统触发全局异常。

网关层捕获异常后，不会向总线抛出 Panic，而是静默切换至栈中的下一个 Provider（如 FMP 或 YFinance），将“推送模式”平滑降级为“轮询模式”，确保 AI 不会致盲。

### 3.4 状态化熔断器 (Stateful Circuit Breaker)

针对 REST API 返回的 402(欠费)、429(限流)、403(无权限) 错误，执行 24 小时硬性熔断。

状态持久化至 data/provider_state.json，支持系统重启后的断点记忆。
