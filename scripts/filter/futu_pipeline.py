import logging
import time
import pandas as pd
import yaml
from pathlib import Path
from typing import Any

from finviz_pipeline import BasePipelineEngine

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class FutuPipelineEngine(BasePipelineEngine):
    """
    港股量化筛选流水线 (基于 Futu OpenD API)
    """
    def __init__(self, config_path: str):
        self.config = self._load_config(config_path)
        self.strategy_name = self.config.get('strategy_name', 'default_strategy')
        
        try:
            from src.plugins.clients.futu.futu_client import FutuClient
            self.futu_client = FutuClient()
        except ImportError:
            logging.error("🚨 缺少 futu-api 或其依赖模块，无法执行港股筛选。")
            self.futu_client = None

    def _load_config(self, path: str) -> dict:
        if not Path(path).exists():
            raise FileNotFoundError(f"配置文件缺失: {path}")
        with open(path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)

    def _build_filters(self):
        """解析 YAML 里的 futu 节点，动态组装富途 Filter 对象"""
        try:
            from futu import SimpleFilter, FinancialFilter, StockField
        except ImportError:
            return []

        filters_list = []
        futu_cfg = self.config.get("futu", {})
        
        # 解析 SimpleFilter (股价、市值、换手率等)
        simple_cfgs = futu_cfg.get("simple_filters", {})
        for field_name, rules in simple_cfgs.items():
            if hasattr(StockField, field_name):
                f: Any = SimpleFilter()
                f.stock_field = getattr(StockField, field_name)
                if "min" in rules:
                    f.filter_min = float(rules["min"])
                if "max" in rules:
                    f.filter_max = float(rules["max"])
                f.is_no_filter = False
                filters_list.append(f)
            else:
                logging.warning(f"⚠️ 无法识别的 SimpleFilter 字段: {field_name}")
                
        # 解析 FinancialFilter (ROE、负债率等)
        fin_cfgs = futu_cfg.get("financial_filters", {})
        for field_name, rules in fin_cfgs.items():
            if hasattr(StockField, field_name):
                f: Any = FinancialFilter()
                f.stock_field = getattr(StockField, field_name)
                if "min" in rules:
                    f.filter_min = float(rules["min"])
                if "max" in rules:
                    f.filter_max = float(rules["max"])
                f.is_no_filter = False
                filters_list.append(f)
            else:
                logging.warning(f"⚠️ 无法识别的 FinancialFilter 字段: {field_name}")

        return filters_list

    def run_pipeline(self, target_layer: str = 'daily') -> pd.DataFrame:
        """执行港股条件选股"""
        if not self.futu_client:
            return pd.DataFrame()

        if not self.futu_client.connect():
            logging.error("🚨 无法连接到 Futu OpenD，请确认 OpenD 已在本地启动 (默认端口 11111)。")
            return pd.DataFrame()

        try:
            from futu import RET_OK, Market
        except ImportError:
            logging.error("🚨 缺少 futu-api 模块，无法执行港股筛选。请使用 `pip install futu-api` 安装。")
            return pd.DataFrame()

        try:
            # 动态组装配置好的过滤器
            filter_list = self._build_filters()
            if not filter_list:
                logging.warning("⚠️ 没有成功解析出任何 Futu 过滤条件，策略阻断。")
                return pd.DataFrame()

            logging.info(f"⏳ 正在向 Futu 发送选股请求，策略: {self.strategy_name} | 挂载条件数: {len(filter_list)}")
            nBegin = 0
            last_page = False
            all_stocks_data = []

            while not last_page:
                ret, ls = self.futu_client.get_stock_filter(
                    market=Market.HK, 
                    filter_list=filter_list, 
                    begin=nBegin
                )

                if ret == RET_OK:
                    last_page, all_count, ret_list = ls
                    nBegin += len(ret_list)

                    for item in ret_list:
                        # 动态提取第一个配置条件（通常是价格，如果没有就填0，避免崩溃）
                        # 真实场景中，这里的列可能更丰富，我们先默认抓取返回的基础字段
                        price_val = item[filter_list[0]] if filter_list else 0.0
                        
                        all_stocks_data.append({
                            "Ticker": f"{item.stock_code}.HK", # 统一后缀
                            "StockName": item.stock_name,
                            "Price": price_val,
                            # 用抓取数量占位 Volume，实际交易会用数据中台重新获取
                            "Volume": 100000 
                        })
                    
                    # 休眠防止触发频率限制 (不超过 10次/30秒)
                    time.sleep(3.5)
                else:
                    logging.error(f"❌ 富途条件选股失败: {ls}")
                    break

            if not all_stocks_data:
                logging.warning("⚠️ 未能从 Futu 筛选出任何符合基础条件的港股。")
                return pd.DataFrame()

            raw_hk_data = pd.DataFrame(all_stocks_data)
            logging.info(f"📊 从 Futu 获取到 {len(raw_hk_data)} 只港股基础数据。")
            return raw_hk_data

        except Exception as e:
            logging.error(f"💥 港股筛选数据拉取发生崩溃: {e}", exc_info=True)
            return pd.DataFrame()
        finally:
            self.futu_client.close()

if __name__ == "__main__":
    import sys
    # 手动指定 yaml 路径进行单元测试
    # 假设该脚本在 scripts/filter 下，yaml 也在同一目录
    yaml_path = Path(__file__).parent / "strategy_pipeline.yaml"
    engine = FutuPipelineEngine(str(yaml_path))
    df = engine.run_pipeline()
    if not df.empty:
        print("\n🚨 港股筛选结果:\n", df.head())
