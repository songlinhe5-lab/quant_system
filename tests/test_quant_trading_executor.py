import os
import pytest
import pandas as pd
from unittest.mock import MagicMock
from scripts.filter.quant_trading_executor import QuantRebalanceExecutor, MockBrokerAdapter

@pytest.fixture
def mock_broker():
    return MockBrokerAdapter()

@pytest.fixture
def mock_pipeline():
    pipeline = MagicMock()
    pipeline.run_pipeline.return_value = pd.DataFrame({
        "Ticker": ["AAPL", "TSLA", "MSFT"],
        "P/E": [15, 20, 10],
        "Volume": [1000000, 2000000, 1500000],
        "Price": [150, 200, 250]
    })
    return pipeline

@pytest.fixture
def quant_executor(mock_broker, mock_pipeline):
    config_path = os.path.join(os.path.dirname(__file__), "mock_config.yaml")
    executor = QuantRebalanceExecutor(config_path, mock_broker)
    executor.pipeline = mock_pipeline
    return executor

def test_execute_daily_rebalance_no_stocks(quant_executor, mock_pipeline):
    mock_pipeline.run_pipeline.return_value = pd.DataFrame()  # Empty DataFrame
    quant_executor.execute_daily_rebalance()
    
    # Assert no orders were executed
    assert len(quant_executor.broker.get_positions()) == 3  # No changes

def test_execute_daily_rebalance_with_stocks(quant_executor, mock_pipeline):
    quant_executor.execute_daily_rebalance(top_n=2)

    # Assert correct orders were executed
    assert "MSFT" in quant_executor.broker.get_positions()  # MSFT added
    assert "OLD_STOCK" not in quant_executor.broker.get_positions()  # OLD_STOCK removed

def test_execute_daily_rebalance_clean_data(quant_executor, mock_pipeline):
    dirty_data = pd.DataFrame({
        "Ticker": ["AAPL", "TSLA"],
        "P/E": ["15.0", "-"],
        "Volume": ["1.5M", "-"],
        "Price": ["150", "200"]
    })
    clean_data = quant_executor._clean_finviz_data(dirty_data)

    # Assert data cleaning works as expected
    assert clean_data["P/E"].iloc[1] == 0  # '-' converted to 0
    assert clean_data["Volume"].iloc[0] == 1500000  # '1.5M' converted to 1500000
    assert clean_data["Price"].iloc[1] == 200  # '200' remains 200