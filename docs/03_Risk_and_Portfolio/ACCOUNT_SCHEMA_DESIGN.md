# **🏦 Quant Empire \- 全域账户体系与资金风控架构设计 (V6.5 融券多空对冲版)**

## **🎯 一、 架构演进背景与核心愿景 (Architecture Vision)**

在早期的 V5.x 架构中，系统主要依赖资金快照和持仓快照进行“现货单向做多”交易。随着策略向“多空双向”及“带杠杆的 Alpha 捕获”演进，旧架构暴露出无法精准风控（如裸卖空）、无法计算真实收益率（忽略了利息与出入金）等痛点。

**V6.5 架构的核心愿景：**

在引入了【最大可买卖测算】、【融资融券池】和【现金流水】接口后，我们的资产与风控架构正式跃迁为\*\*“机构级多空双向杠杆”**与**“精确财务核算”\*\*体系。

底层数据库按业务域划分为三大核心板块，共计 6 张物理表：

1. **🏦 账户与资金域 (Account & Funds)**：管理物理账户元数据、资金状态及绝对现金流。  
2. **🛡️ 持仓与风控域 (Positions & Risk)**：管理多空持仓明细及物理级的最大购买力极值。  
3. **📊 标的融资数据域 (Stock Margin)**：管理全局股票的做空池余量与杠杆费率。

## **🗄️ 二、 实体关系模型 (ER Diagram)**

整个账户体系以 broker\_accounts 为绝对核心，向下呈放射状一对一或一对多挂载各维度的财务数据。

erDiagram  
    BROKER\_ACCOUNTS {  
        int acc\_id PK  
        string trd\_env  
        string acc\_type  
        string security\_firm  
    }  
    ACCOUNT\_FUNDS {  
        int acc\_id PK, FK  
        string currency  
        float total\_assets  
        float cash  
        float power  
    }  
    ACCOUNT\_POSITIONS {  
        int position\_id PK  
        int acc\_id FK  
        string symbol  
        string position\_side  
        float qty  
        float unrealized\_pl  
    }  
    ACCOUNT\_CASH\_FLOW {  
        string cashflow\_id PK  
        int acc\_id FK  
        string clearing\_date  
        string cashflow\_type  
        float cashflow\_amount  
    }  
    ACCOUNT\_TRADING\_LIMITS {  
        int acc\_id PK, FK  
        string symbol PK  
        float max\_margin\_buy  
        float max\_sell\_short  
    }  
    STOCK\_MARGIN\_RATES {  
        string symbol PK  
        boolean is\_short\_permit  
        float short\_pool\_remain  
        float short\_fee\_rate  
    }

    BROKER\_ACCOUNTS ||--o| ACCOUNT\_FUNDS : "拥有资金快照 (1:1)"  
    BROKER\_ACCOUNTS ||--o{ ACCOUNT\_POSITIONS : "包含持仓明细 (1:N)"  
    BROKER\_ACCOUNTS ||--o{ ACCOUNT\_CASH\_FLOW : "产生现金流水 (1:N)"  
    BROKER\_ACCOUNTS ||--o{ ACCOUNT\_TRADING\_LIMITS : "受限于交易额度 (1:N)"

## **💾 三、 SQLite 数据库表结构规范 (DDL)**

* **📍 物理文件映射**: src/core/database.py  
* **逻辑说明**: 扩展底层表结构，严格遵循第三范式与外键级联销毁原则 (ON DELETE CASCADE)。

\-- \==================================================  
\-- 🏦 1\. 账户与资金域  
\-- \==================================================  
\-- 1.1 账户主表 (存储不变的元信息)  
CREATE TABLE IF NOT EXISTS broker\_accounts (  
    acc\_id INTEGER PRIMARY KEY,  
    trd\_env TEXT NOT NULL,  
    acc\_type TEXT,  
    uni\_card\_num TEXT,  
    security\_firm TEXT,  
    acc\_status TEXT,  
    created\_at DATETIME DEFAULT CURRENT\_TIMESTAMP  
);

\-- 1.2 资金状态表 (高频更新)  
CREATE TABLE IF NOT EXISTS account\_funds (  
    acc\_id INTEGER PRIMARY KEY,  
    currency TEXT NOT NULL,  
    total\_assets REAL DEFAULT 0.0,  
    securities\_assets REAL DEFAULT 0.0,  
    cash REAL DEFAULT 0.0,  
    power REAL DEFAULT 0.0,  
    net\_cash\_power REAL DEFAULT 0.0,  
    frozen\_cash REAL DEFAULT 0.0,  
    market\_val REAL DEFAULT 0.0,  
    unrealized\_pl REAL DEFAULT 0.0,  
    realized\_pl REAL DEFAULT 0.0,  
    risk\_level TEXT,  
    updated\_at DATETIME DEFAULT CURRENT\_TIMESTAMP,  
    FOREIGN KEY (acc\_id) REFERENCES broker\_accounts(acc\_id) ON DELETE CASCADE  
);

\-- 1.3 现金流水表 (Append-Only Stream，每日盘后追加)  
CREATE TABLE IF NOT EXISTS account\_cash\_flow (  
    cashflow\_id TEXT PRIMARY KEY,      
    acc\_id INTEGER NOT NULL,  
    clearing\_date TEXT NOT NULL,     \-- YYYY-MM-DD  
    settlement\_date TEXT,  
    currency TEXT NOT NULL,  
    cashflow\_type TEXT,              \-- 交易/入金/利息等  
    cashflow\_direction TEXT,  
    cashflow\_amount REAL NOT NULL,  
    cashflow\_remark TEXT,  
    created\_at DATETIME DEFAULT CURRENT\_TIMESTAMP,  
    FOREIGN KEY (acc\_id) REFERENCES broker\_accounts(acc\_id) ON DELETE CASCADE  
);  
CREATE INDEX IF NOT EXISTS idx\_cashflow\_date ON account\_cash\_flow(acc\_id, clearing\_date);

\-- \==================================================  
\-- 🛡️ 2\. 持仓与风控域  
\-- \==================================================  
\-- 2.1 持仓明细表 (支持做空和同标的多方向持仓)  
CREATE TABLE IF NOT EXISTS account\_positions (  
    position\_id INTEGER PRIMARY KEY,  
    acc\_id INTEGER NOT NULL,  
    symbol TEXT NOT NULL,  
    stock\_name TEXT,  
    position\_side TEXT,              \-- 'LONG' 或 'SHORT'  
    qty REAL NOT NULL,  
    can\_sell\_qty REAL NOT NULL,  
    cost\_price REAL NOT NULL,  
    market\_val REAL DEFAULT 0.0,  
    pl\_val REAL DEFAULT 0.0,  
    pl\_ratio REAL DEFAULT 0.0,  
    today\_pl\_val REAL DEFAULT 0.0,  
    unrealized\_pl REAL DEFAULT 0.0,  
    realized\_pl REAL DEFAULT 0.0,  
    updated\_at DATETIME DEFAULT CURRENT\_TIMESTAMP,  
    UNIQUE(acc\_id, symbol, position\_side), \-- 复合约束防重  
    FOREIGN KEY (acc\_id) REFERENCES broker\_accounts(acc\_id) ON DELETE CASCADE  
);

\-- 2.2 最大可买卖额度测算表 (State / Upsert，发单前动态更新)  
CREATE TABLE IF NOT EXISTS account\_trading\_limits (  
    acc\_id INTEGER NOT NULL,  
    symbol TEXT NOT NULL,  
    price\_ref REAL NOT NULL,         \-- 测算基准价格  
    max\_cash\_buy REAL DEFAULT 0.0,  
    max\_margin\_buy REAL DEFAULT 0.0,  
    max\_position\_sell REAL DEFAULT 0.0,  
    max\_sell\_short REAL DEFAULT 0.0,  
    updated\_at DATETIME DEFAULT CURRENT\_TIMESTAMP,  
    PRIMARY KEY (acc\_id, symbol),  
    FOREIGN KEY (acc\_id) REFERENCES broker\_accounts(acc\_id) ON DELETE CASCADE  
);

\-- \==================================================  
\-- 📊 3\. 全局标的融资融券状态表  
\-- \==================================================  
CREATE TABLE IF NOT EXISTS stock\_margin\_rates (  
    symbol TEXT PRIMARY KEY,  
    is\_long\_permit BOOLEAN,  
    is\_short\_permit BOOLEAN,  
    short\_pool\_remain REAL DEFAULT 0.0,  
    short\_fee\_rate REAL DEFAULT 0.0,  
    im\_long\_ratio REAL DEFAULT 1.0,  
    im\_short\_ratio REAL DEFAULT 1.0,  
    updated\_at DATETIME DEFAULT CURRENT\_TIMESTAMP  
);

## **📦 四、 Python 数据契约定义 (Domain Models)**

* **📍 物理文件映射**: src/core/models.py  
* **逻辑说明**: 定义与数据库 Schema 严格对齐的内存实体，供 EventBus 跨组件传递，保障强类型安全。

from dataclasses import dataclass  
from typing import List, Optional

\# \--- 🏦 账户与资金域 \---  
@dataclass(kw\_only=True)  
class BrokerAccountEntity:  
    acc\_id: int                   
    trd\_env: str                  
    acc\_type: str                 
    uni\_card\_num: str             
    security\_firm: str            
    acc\_status: str             

@dataclass(kw\_only=True)  
class AccountFundEntity:  
    acc\_id: int                   
    currency: str                 
    total\_assets: float           
    cash: float                   
    power: float                  
    frozen\_cash: float            
    market\_val: float             
    unrealized\_pl: float          
    realized\_pl: float          

@dataclass(kw\_only=True)  
class CashFlowEntity:  
    cashflow\_id: int              
    acc\_id: int                   
    clearing\_date: str            
    settlement\_date: str          
    currency: str                 
    cashflow\_type: str            
    cashflow\_direction: str       
    cashflow\_amount: float        
    cashflow\_remark: str        

\# \--- 🛡️ 持仓与风控域 \---  
@dataclass(kw\_only=True)  
class AccountPositionEntity:  
    acc\_id: int                   
    position\_id: int              
    symbol: str                   
    position\_side: str            
    qty: float                    
    can\_sell\_qty: float           
    avg\_cost: float             
    market\_val: float             
    pl\_val: float                 
    unrealized\_pl: float          
    realized\_pl: float          

@dataclass(kw\_only=True)  
class TradingLimitEntity:  
    acc\_id: int                   
    symbol: str                   
    price\_ref: float              
    max\_cash\_buy: float           
    max\_margin\_buy: float         
    max\_position\_sell: float      
    max\_sell\_short: float         
    long\_required\_im: float     

\# \--- 📊 标的融资数据域 \---  
@dataclass(kw\_only=True)  
class StockMarginRateEntity:  
    symbol: str  
    is\_long\_permit: bool          
    is\_short\_permit: bool         
    short\_pool\_remain: float      
    short\_fee\_rate: float         
    im\_long\_ratio: float          
    im\_short\_ratio: float         
    mm\_long\_ratio: float        

## **⏱️ 五、 业务逻辑流转与调度架构 (Execution & Cron Strategy)**

我们在系统中设计了三个不同频段的调度器，以最优的网络成本支撑整个风控核算架构：

* **📍 物理文件映射**:  
  * src/plugins/portfolio/settlement\_engine.py (清算调度)  
  * src/plugins/portfolio/kelly\_sizer.py (JIT测算)  
  * src/plugins/scheduler/task\_scheduler.py (Cron定时器)

### **1\. get\_acc\_cash\_flow (现金流水审计) \- 低频盘后**

* **调度时机**：由 SettlementEngine (清算引擎) 在每日盘后 (EOD) 闭市时自动调用。  
* **业务流转**：定时传入昨日的 clearing\_date，拉取利息扣除、分红、出入金和换汇记录。追加写入 account\_cash\_flow 表。  
* **战略价值**：解决量化系统“账面对不上”的世纪难题。Dashboard 后续可根据此表，画出剔除出入金干扰的**真实资金净值曲线 (TWRR \- 时间加权收益率)**。

### **2\. get\_margin\_ratio (融资融券参数更新) \- 中频日更**

* **调度时机**：由 TaskScheduler 在系统冷启动时，以及每日美东时间 08:30 (盘前) 触发。  
* **业务流转**：提取系统 watch\_list，批量查询券商融券池。更新 stock\_margin\_rates。  
* **战略价值**：为大模型决策提供参考。例如当大模型察觉到某股有崩盘风险想要做空时，如果数据库显示 short\_pool\_remain \== 0，风控管线的 NakedShortRule 会直接物理拦截，防止系统疯狂下发无效空单被拒。

### **3\. acctradinginfo\_query (物理防线极值测算) \- 高频 JIT**

* **调度时机**：JIT (Just-In-Time)，仅在重仓发单前瞬间即时触发。  
* **业务流转**：当 KellyPositionSizer (凯利引擎) 决定动用巨额资金时：  
  1. 通过 RPC 临时向 FutuBroker 发起极限查询。  
  2. Broker 实时拿到真实的 max\_margin\_buy (最大杠杆可买数)。  
  3. 凯利引擎强制执行 min(计算仓位, 物理最大可买) 的修剪逻辑。  
* **战略价值**：彻底消除杠杆交易爆仓风险，风控防御力提升至“物理券商级”。

## **🚀 六、 进阶量化策略赋能 (Advanced Strategy Enablement)**

全新的数据基座将立刻解锁以下华尔街级别的量化玩法：

1. **期权套利避险 (Options Hedge)**：  
   * 通过 short\_fee\_rate 数据，AI 可以发现某些“妖股”的做空利息高达 80% 以上（典型的散户轧空，如 GME）。大模型会自动拉响警报禁止 Naked Short，转而调用 OptionsOddsTool 寻找便宜的 Put 期权进行无损做空。  
2. **净资产收益率 (True NAV)**：  
   * 每天盘后记录 account\_cash\_flow 后，Dashboard 可以区分“交易盈亏”和“入金导致的资产膨胀”，为您出具精确到小数点后四位的净值报表。  
3. **动态维持保证金报警 (Margin Call Alert)**：  
   * 结合 account\_funds 中的 risk\_level 字段与持仓的 maintenance\_margin 要求，当账户逼近 Margin Call 爆仓线时，系统可自动绕过大模型，通过紧急任务线强平流动性最好的资产，实现断臂求生。

## **⚙️ 七、 代码架构设计与核心组件 (Code Architecture & Components)**

为了支撑上述复杂的账户与风控业务域，Python 代码架构严格遵循 **事件驱动架构 (EDA)** 与 **物理状态隔离** 的原则。

### **1\. 核心运行组件构成 (System Components)**

* **🏦 FutuBroker (物理网关层)**：全权掌管与底层券商（富途 C++ 动态库）的 TCP/IP 通信。  
* **🧠 MemoryPortfolio (资管内存层 \- Shadow State)**：系统唯一的“L1 极速缓存”。它监听同步事件并在内存中构建 self.account\_data 和 self.positions，实现微秒级 (µs) 零延迟对账。  
* **🛡️ RiskPipeline (终极风控层)**：订单发往 Broker 前的“断头台”。包含 NakedShortRule、CapitalSizingRule 等。  
* **🧹 SettlementEngine (清算引擎)**：中后台大管家。维护定时器 (Cron)，强制触发 EOD 对账与现金流水拉取。  
* **💾 DataRecorder (持久化刻录机)**：EventBus 的旁观者，默默将事件异步 (asyncio.to\_thread) 写入 6 张 SQLite 物理表中。

### **2\. 状态流转与 JIT 风控拓扑 (Event Flow Diagram)**

这种架构从物理上避免了高频行情下的**数据库锁竞争 (Database Lock)** 和**脏读 (Dirty Read)**：

#### **场景 A：盘前/盘后常规快照同步**

sequenceDiagram  
    participant Sched as SettlementEngine  
    participant Broker as FutuBroker  
    participant Bus as EventBus  
    participant Mem as MemoryPortfolio  
    participant DB as DataRecorder

    Note over Sched, Broker: 1\. 触发周期性对账或冷启动  
    Sched-\>\>Bus: publish(EODSyncRequestEvent)  
    Bus-\>\>Broker: on\_eod\_sync()  
      
    Note over Broker, Bus: 2\. 物理网络请求与聚合  
    Broker-\>\>Broker: ctx.get\_acc\_list() \-\> Real Acc IDs  
    Broker-\>\>Broker: ctx.accinfo\_query()  
    Broker-\>\>Broker: ctx.position\_list\_query()  
      
    Broker-\>\>Bus: publish\_threadsafe(AccountSyncEvent)  
    Broker-\>\>Bus: publish\_threadsafe(PositionSyncEvent)

    Note over Bus, DB: 3\. 双轨并行：内存极速对齐 \+ 旁路异步落盘  
    par 内存极速更新 (Latency: \<0.1ms)  
        Bus-\>\>Mem: on\_account\_sync()  
        Mem-\>\>Mem: Update self.account\_data / frozen\_cash  
        Bus-\>\>Mem: on\_position\_sync()  
        Mem-\>\>Mem: Clear & Update self.positions  
    and 异步物理存盘 (Latency: I/O Bound)  
        Bus-\>\>DB: on\_account\_sync()  
        DB-\>\>DB: upsert\_broker\_account() & insert\_account\_history()  
        Bus-\>\>DB: on\_position\_sync()  
        DB-\>\>DB: upsert\_account\_positions()  
    end

#### **场景 B：大额订单 JIT (即时) 风控流向图**

graph TD  
    classDef core fill:\#1E293B,stroke:\#3B82F6,stroke-width:2px,color:\#F8FAFC  
    classDef action fill:\#10B981,stroke:\#059669,stroke-width:2px,color:\#FFFFFF  
    classDef risk fill:\#EF4444,stroke:\#DC2626,stroke-width:2px,color:\#FFFFFF

    A\[🧠 AIAgentStrategy\] \--\>|发出强买入 Signal| B(🧮 KellyPositionSizer)  
    B \--\>|发现资金需求极大| C{是否需要调用杠杆?}  
    C \-- Yes \--\> D\[RPC 呼叫 FutuBroker\]  
    D \--\>|执行 acctradinginfo\_query| E\[获取 max\_margin\_buy\]  
    E \--\> F\[KellySizer 重新裁剪目标仓位\]  
    C \-- No \--\> F  
    F \--\>|投递意向单| G(🛡️ RiskPipeline)  
    G \--\>|执行 CapitalSizingRule| H{内存 Cash 是否足够?}  
    H \-- Yes \--\> I\[放行 OrderEvent\] class I action  
    H \-- No \--\> J\[拦截并熔断\] class J risk

通过这一套高度正交的组件交互设计，我们的资金状态机做到了\*\*“查询零延迟、容灾全持久、风控物理级”\*\*。即便拔掉数据库网线，MemoryPortfolio 也能依靠内存快照保证当天交易的绝对安全。