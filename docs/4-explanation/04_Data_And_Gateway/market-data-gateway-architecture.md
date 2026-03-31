# **🔀 Quant Empire \- 全域市场路由网关架构设计 (Data Gateway Blueprint)**

在极高频的量化交易系统中，数据源（Provider）的稳定性与低延迟决定了 AI 决策的生死。本架构旨在构建一个**配置驱动、资产感知、具备硬核自愈能力**的全域数据路由网关（Data Gateway）。

## **🎯 一、 需求背景与核心愿景 (The Why)**

### **1\. 痛点分析**

* **单点故障 (SPOF)**：如果系统强依赖单一券商（如富途），一旦其由于断网或维护导致 WebSocket 断开，整个交易中台将瞬间“致盲”，引发严重的敞口裸露风险。  
* **连接数限制**：券商对实时推送流的订阅数量往往有严格的限额（Quota）。若将全市场的标的盲目订阅，会瞬间触发封禁。

### **2\. 核心架构愿景**

* **多梯队容灾 (Multi-Tier Failover)**：核心标的走券商直连（FutuOpenD / Finnhub）获取毫秒级 L1/L2 实时推送；一旦断连，瞬间静默降级至第三方数据源（YFinance）进行 REST 轮询兜底。  
* **读写能力分发**：将 Quote (实时快照)、Historical (历史预热) 和 News (非结构化情报) 智能分发到最擅长该领域的外部引擎。

## **⚙️ 二、 路由拓扑与数据流转 (Architecture & Data Flow)**

系统采用 **“双轨驱动 (Dual-Track)”** 路由机制，行情量价数据走**严格主备互斥**，突发新闻情报走**全域并发广播**。

graph TD  
    %% \================= 样式定义 \=================  
    classDef core fill:\#1E293B,stroke:\#3B82F6,stroke-width:2px,color:\#F8FAFC  
    classDef gateway fill:\#F59E0B,stroke:\#D97706,stroke-width:3px,color:\#FFFFFF,rx:10,ry:10  
    classDef provider fill:\#10B981,stroke:\#059669,stroke-width:2px,color:\#FFFFFF  
    classDef fallback fill:\#64748B,stroke:\#475569,stroke-width:2px,color:\#FFFFFF,stroke-dasharray: 5 5

    %% \================= 节点定义 \=================  
    EB(((⚡ EventBus\\n异步事件总线))) class EB core  
    GW\[🔀 MarketDataGateway\\n全域路由分配中心\] class GW gateway

    subgraph 📡 第一梯队 (主行情源 \- 高速 WebSocket)  
        FINN\[Finnhub Provider\\n专精 US 市场\] class FINN provider  
        FUTU\[Futu Provider\\n专精 HK/US 市场\] class FUTU provider  
    end

    subgraph 🛡️ 第二梯队 (兜底源 \- REST 轮询)  
        YF\[YFinance Provider\\n全市场兜底 / 历史预热\] class YF fallback  
    end

    subgraph 📰 第三梯队 (非结构化情报泵)  
        NEWS\[Finnhub/AKShare News\\n全市场并发突发新闻\] class NEWS provider  
    end

    %% \================= 数据流转 \=================  
    EB \== 1\. 策略下发 SubscribeRequest \==\> GW  
    EB \-. 2\. 节点汇报 ProviderStatus .-\> GW

    GW \-- 3a. 互斥分配 US 标的 \--\> FINN  
    GW \-- 3a. 互斥分配 HK 标的 \--\> FUTU  
    GW \-. 3b. 主节点挂掉时, 降级调拨 .-\> YF  
    GW \-- 3c. 新闻全域广播请求 \--\> NEWS

    FINN \== 4\. 推流 TickEvent \==\> EB  
    FUTU \== 4\. 推流 TickEvent \==\> EB  
    YF \== 4\. 兜底 Tick/History \==\> EB  
    NEWS \== 4\. 推送 NewsEvent \==\> EB

## **🔗 三、 核心组件与物理文件映射 (Component Mapping)**

路由矩阵的落地严格遵循微内核架构，逻辑对应工程中的以下物理文件：

| 核心组件 | 物理文件路径 | 核心职责 |
| :---- | :---- | :---- |
| **中央调度枢纽** | src/plugins/providers/market/market\_data\_gateway.py | 监听订阅请求与节点健康度，执行 \_rebalance\_routing 动态运力调拨。 |
| **第一梯队 (美股)** | src/plugins/providers/market/finnhub\_market\_provider.py | 利用 WebSocket 提供无极低延迟的 US 标的 Tick 流。 |
| **第一梯队 (港股)** | src/plugins/providers/market/futu\_provider.py | 通过 FutuOpenD 专线提供港股 L2 级别物理挂单与行情。 |
| **第二梯队 (兜底)** | src/plugins/providers/market/yfinance\_market\_provider.py | 具备全局异步锁 (\_yf\_lock)，专攻冷启动历史数据预热与断网后的 REST 轮询。 |

## **🛠️ 四、 路由引擎四大核心机制 (Core Mechanisms)**

### **1\. 资产嗅探与端点分发 (Asset Sniffing)**

网关接收到目标 Symbol 后，通过前缀探测法（如 US.AAPL, HK.00700）识别底层资产类别（Asset Class）。并根据系统内置的规则，将流量导向合规的 Provider 队列。

### **2\. 量价互斥主备容灾 (Failover & Mutual Exclusion)**

对于基础量价流 (Tick)：

* 资源分配是**绝对互斥**的。如果 Finnhub 成功领取了 US.AAPL，那么 YFinance 绝对不会被唤醒，极大地节省了系统网络与内存开销。  
* 当主节点（如 Finnhub）遭遇 429 封禁或断线，它会向 EventBus 抛出 status=ERROR，网关瞬间捕获并触发 \_rebalance\_routing，将被遗弃的标的平滑转移给下一个处于 CONNECTED 状态的备用节点。

### **3\. 情报全域并发广播 (Broadcast Routing)**

对于非结构化情报（News）：

* 资讯**不采用**主备互斥机制。网关发现存在拥有 subscribe\_news 契约能力的插件（如 Finnhub News, AKShare News），会全域广播任务，让多路雷达同时工作，确保突发事件捕获的召回率达到 100%。

### **4\. 动态运力调拨计算 (Differential Rebalancing)**

网关不采用粗暴的“全删全加”，而是通过 Python 的 Set 集合差集运算，精准计算出 to\_add 和 to\_remove 的标的清单，发送最小粒度的控制指令给 Provider，防止券商接口限流。

## **📜 五、 路由配置蓝图 (Configuration Blueprint)**

系统的容灾优先级完全由 `config.yaml` 或者代码内部的静态映射表决定，无需任何业务代码修改即可调整梯队。以下为内置硬路由优先级表示例：

```python
# src/plugins/providers/market/market_data_gateway.py 内置硬路由优先级  
self.routing_rules = {  
    # 美股：Finnhub(高速 WS) 优先，Futu(券商) 次之，YFinance(轮询) 兜底  
    "US": ["FinnhubMarketProvider", "FutuMarketProvider", "YFinanceMarketProvider"],  
    # 港股：Futu(券商) 绝对主力，YFinance 兜底  
    "HK": ["FutuMarketProvider", "YFinanceMarketProvider"]  
}
```

**💡 运维启示**：

如果您想在未来接入例如 Polygon.io 或 Alpaca 等新的数据源，只需在 src/plugins/providers/ 下新建一个继承 BaseComponent 的 Provider 类，然后在网关的 routing\_rules 数组第一顺位加入它的名字即可。系统会自动将它提升为第一主力流！