from datetime import datetime
import sqlite3

import pandas as pd
import numpy as np
from typing import Dict, Any, List

class QuantScreenerEngine:
    """
    🌟 高度可定制化的量化筛选与排行引擎
    遵循单一职责原则，专门负责基于 DataFrame 的矢量化逻辑运算
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化引擎配置
        :param config: 包含 'filters' (绝对过滤条件) 和 'ranking' (打分权重) 的配置字典
        """
        self.filters = config.get("filters", {})
        self.ranking_weights = config.get("ranking_weights", {})
        
    def _apply_filters(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        根据配置的条件进行矢量化布尔过滤
        """
        filtered_df = df.copy()
        for column, rules in self.filters.items():
            if column not in filtered_df.columns:
                print(f"⚠️ 警告: 数据源缺失字段 '{column}'，已跳过该过滤规则。")
                continue
            
            # 动态应用各种操作符
            if ">" in rules:
                filtered_df = filtered_df[filtered_df[column] > rules[">"]]
            if ">=" in rules:
                filtered_df = filtered_df[filtered_df[column] >= rules[">="]]
            if "<" in rules:
                filtered_df = filtered_df[filtered_df[column] < rules["<"]]
            if "<=" in rules:
                filtered_df = filtered_df[filtered_df[column] <= rules["<="]]
            if "==" in rules:
                filtered_df = filtered_df[filtered_df[column] == rules["=="]]
                
        return filtered_df

    def _normalize_factors(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        核心算法：Z-Score 标准化。
        将不同量纲的数据（如股价、增长率）转化为均值为0、标准差为1的相对得分，
        使得不同指标之间可以安全相加。
        """
        normalized_df = pd.DataFrame(index=df.index)
        for factor in self.ranking_weights.keys():
            if factor in df.columns:
                # 矢量化计算 Z-Score: (X - Mean) / Std
                mean = df[factor].mean()
                std = df[factor].std()
                if std > 0:
                    normalized_df[f"{factor}_zscore"] = (df[factor] - mean) / std
                else:
                    normalized_df[f"{factor}_zscore"] = 0
        return normalized_df

    def _calculate_total_score(self, df: pd.DataFrame, z_scores_df: pd.DataFrame) -> pd.DataFrame:
        """
        根据配置的权重计算总得分并排行
        """
        df = df.copy()
        df["Total_Score"] = 0.0
        
        for factor, weight in self.ranking_weights.items():
            z_col = f"{factor}_zscore"
            if z_col in z_scores_df.columns:
                df["Total_Score"] += z_scores_df[z_col] * weight
                
        # 根据总得分降序排列
        df = df.sort_values(by="Total_Score", ascending=False)
        # 添加排名序号列
        df.insert(0, "Rank", range(1, len(df) + 1))
        return df

    def run(self, raw_data: pd.DataFrame) -> pd.DataFrame:
        """
        执行完整的筛选与排行流水线 (Pipeline 模式)
        """
        print(f"⚙️ 引擎启动：初始股票池容量 -> {len(raw_data)} 只")
        
        # 1. 绝对条件过滤 (Hard Filters)
        survivors = self._apply_filters(raw_data)
        print(f"   - 过滤后剩余 -> {len(survivors)} 只")
        
        if survivors.empty:
            print("🚨 无任何股票满足当前过滤条件！")
            return survivors
            
        # 2. 因子标准化 (Normalization)
        z_scores = self._normalize_factors(survivors)
        
        # 3. 加权打分与排行 (Scoring & Ranking)
        final_ranked_df = self._calculate_total_score(survivors, z_scores)
        print(f"✅ 排行完成：最高得分 -> {final_ranked_df['Total_Score'].iloc[0]:.2f}")
        
        return final_ranked_df

class SQLiteStorageAdapter:
    """
    🌟 方案 C: SQLite IPC 通信适配器
    遵循依赖倒置原则，负责打分引擎(写入端)与量化交易系统(读取端)的解耦桥接。
    """
    def __init__(self, db_path: str = "quant_system.db", table_name: str = "daily_screener_results"):
        self.db_path = db_path
        self.table_name = table_name
        self.create_table()  # 初始化时检查并创建数据表

    def create_table(self):
        """
        显式创建 daily_screener_results 表
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.table_name} (
                    Ticker TEXT,
                    PE_Ratio REAL,
                    ROIC REAL,
                    Revenue_Growth REAL,
                    Market_Cap REAL,
                    Total_Score REAL,
                    Rank INTEGER,
                    date TEXT
                )
            """)
            print(f"✅ 数据表 {self.table_name} 已创建。")

    def save_results(self, df: pd.DataFrame):
        """
        【写入端】供 QuantScreenerEngine 运行完毕后调用
        利用 Pandas 高效批量落盘，自动记录计算日期。
        """
        if df.empty:
            print("⚠️ 结果集为空，跳过数据库写入。")
            return

        save_df = df.copy()
        # 注入时间戳，作为后续按日查询的分区键
        save_df['date'] = datetime.now().strftime('%Y-%m-%d')
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                # 矢量化批量写入数据库，如果表不存在则自动创建，存在则追加 (append)
                save_df.to_sql(self.table_name, con=conn, if_exists='append', index=False)
            print(f"💾 排行结果已安全落盘至 SQLite -> 表: {self.table_name}")
        except Exception as e:
            print(f"🚨 数据库写入失败: {e}")
            raise

    def get_today_targets(self, top_n: int = 3) -> List[str]:
        """
        【读取端】供 QuantRebalanceExecutor 盘中/盘前拉取调用
        直接使用 SQL 提取当日排行最高的 N 只股票，零解析开销。
        """
        today = datetime.now().strftime('%Y-%m-%d')
        query = f"""
            SELECT Ticker FROM {self.table_name} 
            WHERE date = ? 
            ORDER BY Rank ASC 
            LIMIT ?
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (today, top_n))
                rows = cursor.fetchall()
                # 提取元组中的字符串
                target_tickers = [row[0] for row in rows]
                
                if not target_tickers:
                    print(f"⚠️ 警告: 数据库中未找到 [{today}] 的筛选结果！")
                
                return target_tickers
        except sqlite3.OperationalError:
            print(f"🚨 数据库表 {self.table_name} 不存在或连接失败，可能今天尚未运行筛选引擎。")
            return []

# ================= 测试用例演示 (方案C 全链路) =================
if __name__ == "__main__":
    # 1. 模拟数据获取层 (生成测试用的 Pandas DataFrame)
    np.random.seed(42)
    mock_data = pd.DataFrame({
        "Ticker": [f"STOCK_{i}" for i in range(1, 1001)],
        "PE_Ratio": np.random.uniform(5, 100, 1000),      # 市盈率
        "ROIC": np.random.uniform(-5, 40, 1000),          # 资本回报率
        "Revenue_Growth": np.random.uniform(-0.2, 0.8, 1000), # 营收增长率
        "Market_Cap": np.random.uniform(10, 500, 1000)    # 市值 (十亿)
    })
    
    # 2. 高度可定制化的策略配置 (业务层只需修改这个字典)
    strategy_config = {
        # 过滤条件：我们只看 PE 小于 30，且 ROIC 大于 15，市值大于 50亿 的基本面健康企业
        "filters": {
            "PE_Ratio": {"<": 30},
            "ROIC": {">": 15},
            "Market_Cap": {">": 50}
        },
        # 打分排行权重：在剩下的股票里，重点看重营收增长（占60%），兼顾 ROIC 的高度（占40%），
        # 注意：如果是负向指标(如PE越低越好)，权重可以设为负数。
        "ranking_weights": {
            "Revenue_Growth": 0.6,
            "ROIC": 0.4,
            "PE_Ratio": -0.2  # 稍微奖励 PE 更低的股票
        }
    }
    
    # 3. 初始化引擎并运行
    screener = QuantScreenerEngine(strategy_config)
    ranked_results = screener.run(mock_data)
    
    # 4. 打印排名前 5 的最终结果
    print("\n🏆 Top 5 股票推荐榜单:")
    print(ranked_results.head(5).to_string(index=False))
    
    # 5. 保存结果到数据库 (供执行器读取)
    db_adapter = SQLiteStorageAdapter(
        db_path="/Users/stephenhe/Development/workspace/quant_system/data/quant_system.db", 
        table_name="daily_screener_results"
    )
    db_adapter.save_results(ranked_results)