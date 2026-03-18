# **🖥️ Quant Empire \- 系统级遥测与高可用架构设计 (System Observability)**

## **🎯 一、 需求背景与核心愿景 (The Why)**

在极高频和高度自动化的多智能体量化系统中，**“不知道系统快崩溃了”比“策略暂时亏钱”更可怕**。

如果云端 VPS 出现内存泄漏被操作系统 OOM (Out Of Memory) 无情抹杀，或者券商 API 延迟飙升到 2000ms 以上导致大模型依然按照几十秒前的“幻觉价格”下发订单，将导致灾难性的滑点与资金套牢。

因此，我们引入了 **Mission Control (核心系统级遥测)** 机制，将底层硬件与网络状态彻底透明化，并赋予风控系统“硬核物理熔断”的能力。

## **⚙️ 二、 遥测架构与数据流转 (Architecture & Data Flow)**

在早期的战术迭代中，遥测探测往往被临时塞入交易循环。但在最终的工业级架构中，我们严格遵循 **单一职责原则 (SRP)**，将遥测探针剥离为独立的被动观测引擎。

graph TD  
    %% \================= 样式定义 \=================  
    classDef core fill:\#1E293B,stroke:\#3B82F6,stroke-width:2px,color:\#F8FAFC  
    classDef probe fill:\#10B981,stroke:\#059669,stroke-width:2px,color:\#FFFFFF  
    classDef risk fill:\#EF4444,stroke:\#DC2626,stroke-width:2px,color:\#FFFFFF  
    classDef storage fill:\#64748B,stroke:\#475569,stroke-width:2px,color:\#FFFFFF,stroke-dasharray: 5 5  
    classDef ui fill:\#F59E0B,stroke:\#D97706,stroke-width:2px,color:\#FFFFFF

    %% \================= 节点定义 \=================  
    A\[🖥️ SystemMonitorEngine\\n独立硬件与网络探针\] class A probe  
    EB(((⚡ EventBus\\n异步事件总线))) class EB core

    subgraph 🛡️ 物理熔断域 (Kill Switch)  
        C\[RiskPipeline\\n风控管线\] class C risk  
        C1{SystemHealthRule\\n指标是否超标?} class C1 risk  
        C2\[⛔ 物理熔断\\n拦截一切新开仓\] class C2 risk  
    end

    subgraph 💾 旁路审计域 (Audit Storage)  
        D\[DataRecorder\\n数据刻录机\] class D storage  
        D1\[(SQLite\\nsystem\_telemetry表)\] class D1 storage  
    end

    subgraph 🌌 观测指挥域 (Mission Control)  
        E\[Dashboard UI\\n全息大屏前端\] class E ui  
    end

    %% \================= 流转逻辑 \=================  
    A \== 1\. 定时采集 psutil/网络时差 \==\> EB  
    EB \== 2\. 派发 SystemTelemetryEvent \==\> C  
    EB \-. 2\. 派发 SystemTelemetryEvent .-\> D

    C \--\> C1  
    C1 \-- Yes (如 OOM/断网) \--\> C2

    D \-. 3\. 异步入库 .-\> D1  
    D1 \-. 4\. 前端 @st.cache 轮询读取 .-\> E

## **🔗 三、 核心组件与物理代码映射 (Component Mapping)**

| 核心组件 | 物理文件路径 | 核心职责 |
| :---- | :---- | :---- |
| **生产者 (Producer)** | src/plugins/providers/system\_monitor\_engine.py | 纯粹的 IT 运维组件。定时调用 psutil 读取硬件状态并计算 Tick 物理滑点，打包抛出 SystemTelemetryEvent。**绝对不干涉**金融交易逻辑。 |
| **消费者 1：风控防线** | src/plugins/risk/rules.py (SystemHealthRule 类) | 被动监听遥测事件。发现内存飙升或网络瘫痪时，拥有在发单前最后一刻的“物理拔网线”特权。 |
| **消费者 2：旁路刻录** | src/plugins/portfolio/data\_recorder.py | 提取遥测事件并将其异步落地至 SQLite 的 system\_telemetry 表。 |
| **全息观测站 (UI)** | dashboard.py | 每 3 秒轮询数据库，绘制极速平滑的 CPU/RAM/延迟时序波形图。 |

## **📊 四、 核心遥测指标与熔断矩阵 (Metrics & Kill Switch Matrix)**

系统共采集并展示 4 项核心物理指标，每项指标均带有明确的**预警 (Warning)** 与 **熔断 (Kill Switch)** 梯级机制。

### **1\. 💾 RAM USAGE (物理内存水位 & OOM 风险)**

* **数据来源**：psutil.virtual\_memory().percent  
* **业务意义**：防止 FeatureEngine 缓存过大、大模型上下文无限堆叠导致的内存泄漏。  
* **响应矩阵**：  
  * \< 80%：🟢 **Safe** (系统健康)。  
  * 80% \- 90%：🟡 **Warning**。Dashboard 亮黄灯，提示运维预警。  
  * \> 90%：🔴 **Kill Switch 触发**。SystemHealthRule **直接掐断一切新开仓请求**，但允许平仓释放保证金。

### **2\. 🌐 API LATENCY (端到端物理延迟)**

* **数据来源**：SystemContext.now\_ts \- TickEvent.timestamp (采用 EMA 指数平滑算法过滤偶尔的尖刺，剔除历史补发数据洪峰)。  
* **业务意义**：精准反映从交易所生成 Tick，穿过太平洋光缆、券商网关，最终到达本机事件总线的**真实物理时差**。比单纯的 Ping 测速更能反映严重滑点风险。  
* **响应矩阵**：  
  * \< 500 ms：🟢 **Ultra Fast** (光速响应)。  
  * 500 \- 1500 ms：🟡 **Degraded** (网络拥堵)。  
  * \> 1500 ms：🔴 **Kill Switch 触发**。判定为弱网状态，底层禁止依据过时/幻觉价格进行买入对赌。

### **3\. 🖥️ CPU LOAD (算力饱和度)**

* **数据来源**：psutil.cpu\_percent(interval=None)  
* **业务意义**：CPU 长期满载会导致 Python 的 GIL (全局解释器锁) 严重争抢，拖慢核心异步事件循环 (Event Loop)。  
* **响应矩阵**：  
  * \< 70%：🟢 **Normal**。  
  * \> 85%：🔴 **Overload**。触发软降级：系统应考虑降低新闻抓取频率或暂停后台批处理任务，让渡算力给实时交易管线。

### **4\. 📨 EVENT QUEUE BACKLOG (总线吞吐与积压拥堵量)**

* **数据来源**：EventBus.\_active\_tasks 及活跃协程数。  
* **业务意义**：衡量系统消化信息的“肠胃健康度”。积压量攀升说明消费者（如数据库 I/O 阻塞、LLM 推理卡死）处理过慢，产生系统级“便秘”。  
* **响应矩阵**：  
  * \< 50 条：🟢 **Healthy**。  
  * \> 200 条：🟡 **Warning**。可能遭遇了开盘瞬间的 Tick 风暴。  
  * \> 500 条：🔴 **Critical**。系统存在并发死锁风险，触发高级警报。

## **🚀 五、 大屏监控展现层 (Dashboard UI/UX)**

在 dashboard.py 中，遥测面板采用了 **“四宫格数值卡片 \+ 多轨波形图”** 的 NASA 级监控台设计风格。

### **1\. 顶层：实时指示卡片矩阵 (Metric Cards)**

* 使用 Streamlit 的 st.columns(4) 布局，平铺展示最新帧的遥测 KPI。  
* 利用 delta\_color="inverse" 机制：当内存或延迟超标时，视觉上立刻以强烈的**警示红 (Alert Red)** 刺破屏幕，抓取操作员注意力。

### **2\. 中层：高频波形示波器 (Telemetry Oscilloscopes)**

使用 Plotly (make\_subplots) 绘制并排的时序折线图（默认展示最近的微观趋势）：

* **左图 \[硬件资源\]**：蓝线 (CPU) 与紫线 (RAM) 共存，直观暴露是否发生了因 CPU 满载导致的内存雪崩。  
* **中图 \[API 延迟\]**：绿线带有阴影填充 (fill='tozeroy')。一旦出现网络尖刺，深色背景下会呈现明显的“脉冲山峰”。  
* **右图 \[总线健康度\]**：展示当前排队处理的任务数，反映并发系统的吞吐能力。

### **3\. 无感刷新机制**

* **前端准实时轮询**：Dashboard 凭借 @st.cache\_data(ttl=5) 机制，每 5 秒自动提取数据库 system\_telemetry 表中的切片并重绘波形，实现无刷新的工业级极客监控体验。

## **📢 六、 报警与通知集成 (Notification Integration)**

为了实现彻底的无人值守，遥测引擎深度挂钩了 NotificationProvider（如 Feishu/钉钉 Webhook）。

1. **心跳播报 (Heartbeat)**：系统每天盘前/盘后，自动向手机发送当前 CPU、RAM 及磁盘容量摘要。  
2. **熔断强击 (Critical Alert)**：当 SystemHealthRule 触发熔断时，风控引擎将立刻通过 NotificationEvent(msg\_type="TEXT", level="ERROR") 向群机器人发送紧急红色卡片报警，并附带当前的物理超标数值。

## **🛠️ 七、 故障排查标准操作指南 (Troubleshooting SOP)**

当大屏出现标红报警时，运维人员应立即按照以下 SOP 进行排查：

1. **OOM 内存报警排查**：  
   * **动作**：检查 SQLite 数据库文件体积是否过大，或者是否开启了过多股票的 Tick 订阅导致 Pandas 内存暴增。  
   * **应急**：重启 main.py 即可释放内存，系统的 DataRecorder 和 MemoryPortfolio 具备状态恢复能力，资金不会丢失。  
2. **API 延迟报警排查**：  
   * **动作**：登录 VPS，使用 ping 命令测试券商网关 IP。检查是否是被云厂商限制了网络带宽。  
   * **应急**：在 config.yaml 中关闭部分低优先级的市场监控标的，减少带宽占用。  
3. **Queue Backlog (队列积压) 排查**：  
   * **动作**：查看 error.log，通常是因为大模型请求一直处于 Pending 状态且未配置合理的 timeout。  
   * **应急**：系统已内置超时丢弃机制。若积压不下降，说明某个同步函数（如 requests）阻塞了异步事件循环。检查最新提交的插件代码是否违背了异步编程纪律。