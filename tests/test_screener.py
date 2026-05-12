import pytest
import pandas as pd
import tempfile
import os
import sqlite3
from datetime import datetime

# 引入被测组件
from scripts.filter.run_screener import clean_screener_data
from scripts.filter.dynamic_screener import QuantScreenerEngine, SQLiteStorageAdapter
from scripts.filter.finviz_pipeline import BasePipelineEngine, FinvizPipelineEngine
from scripts.filter.futu_pipeline import FutuPipelineEngine
from scripts.filter.pipeline_factory import MarketPipelineFactory

@pytest.fixture
def mock_financial_data():
    """构造含字符串噪音的金融数据"""
    return pd.DataFrame({
        "Ticker": ["AAPL", "TSLA", "ZOMBIE"],
        "P/E": ["15.5", "40.0", "-"],
        "Volume": ["10.5M", "500K", "100"]
    })

@pytest.fixture
def temp_db_path():
    """创建隔离的临时 SQLite 数据库，测试完自动销毁"""
    fd, path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    
    # 初始化表结构 (与生产环境保持一致)
    with sqlite3.connect(path) as conn:
        conn.execute('''
            CREATE TABLE daily_screener_results (
                date TEXT NOT NULL,
                Rank INTEGER NOT NULL,
                Ticker TEXT NOT NULL,
                Total_Score REAL NOT NULL,
                PRIMARY KEY (date, Ticker)
            )
        ''')
    yield path
    os.remove(path)

class TestQuantScreener:
    
    def test_clean_screener_data(self, mock_financial_data):
        """测试数据清洗功能 (处理 M, K 及特殊字符)"""
        clean_df = clean_screener_data(mock_financial_data)
        
        # 验证 AAPL 的 10.5M 是否成功转换为 10500000
        assert clean_df.loc[0, "Volume"] == 10500000.0
        # 验证 TSLA 的 500K 是否成功转换为 500000
        assert clean_df.loc[1, "Volume"] == 500000.0
        # 验证 ZOMBIE 的 "-" 是否被转换为 0.0
        assert clean_df.loc[2, "P/E"] == 0.0

    def test_screener_engine_ranking(self):
        """测试核心打分排行逻辑 (Z-Score 验证)"""
        clean_data = pd.DataFrame({
            "Ticker": ["STOCK_A", "STOCK_B", "STOCK_C"],
            "P/E": [10, 20, 30],         # A 最低 (最好)
            "Volume": [1000, 2000, 3000] # C 最高 (最好)
        })
        
        # 策略：极度偏好低估值，无视成交量
        config = {"filters": {}, "ranking_weights": {"P/E": -1.0, "Volume": 0.0}}
        engine = QuantScreenerEngine(config)
        result = engine.run(clean_data)
        
        # 预期 STOCK_A 因为 P/E 最低，排名第 1
        assert result.iloc[0]["Ticker"] == "STOCK_A"
        assert result.iloc[0]["Rank"] == 1

    def test_sqlite_adapter_write_and_read(self, temp_db_path):
        """测试数据库总线的全链路闭环 (持久化与防重复)"""
        adapter = SQLiteStorageAdapter(db_path=temp_db_path, table_name="daily_screener_results")
        
        # 模拟引擎生成的结果
        mock_result = pd.DataFrame({
            "Rank": [1, 2],
            "Ticker": ["NVDA", "AMD"],
            "Total_Score": [9.9, 8.8]
        })
        
        # 1. 测试写入
        adapter.save_results(mock_result)
        
        # 2. 测试重复写入防碰撞 (依靠 DataFrame to_sql 的 append 模式和主键)
        # 在 SQLite 中，如果有重复主键，to_sql 默认会报错。我们在单测中捕获以确认拦截生效
        with pytest.raises(Exception):
            adapter.save_results(mock_result)
            
        # 3. 测试读取
        targets = adapter.get_today_targets(top_n=1)
        assert len(targets) == 1
        assert targets[0] == "NVDA"


class TestMarketPipelineFactory:
    def test_create_returns_market_specific_pipeline(self, tmp_path):
        config_path = tmp_path / "strategy_pipeline.yaml"
        config_path.write_text("strategy_name: test_strategy\n", encoding="utf-8")

        us_pipeline = MarketPipelineFactory.create("US", str(config_path))
        hk_pipeline = MarketPipelineFactory.create("HK", str(config_path))

        assert isinstance(us_pipeline, FinvizPipelineEngine)
        assert isinstance(hk_pipeline, FutuPipelineEngine)
        assert isinstance(us_pipeline, BasePipelineEngine)
        assert isinstance(hk_pipeline, BasePipelineEngine)

    def test_create_rejects_invalid_market(self, tmp_path):
        config_path = tmp_path / "strategy_pipeline.yaml"
        config_path.write_text("strategy_name: test_strategy\n", encoding="utf-8")

        with pytest.raises(ValueError, match="不支持的市场"):
            MarketPipelineFactory.create("CN", str(config_path))