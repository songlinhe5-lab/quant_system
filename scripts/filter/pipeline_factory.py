from __future__ import annotations

from typing import ClassVar, Type

from finviz_pipeline import BasePipelineEngine, FinvizPipelineEngine
from futu_pipeline import FutuPipelineEngine


class MarketPipelineFactory:
    """按市场选择具体筛选策略的工厂。"""

    _registry: ClassVar[dict[str, Type[BasePipelineEngine]]] = {
        "US": FinvizPipelineEngine,
        "HK": FutuPipelineEngine,
    }

    @classmethod
    def supported_markets(cls) -> list[str]:
        return sorted(cls._registry.keys())

    @classmethod
    def create(cls, market: str, config_path: str) -> BasePipelineEngine:
        market_key = market.upper()
        engine_cls = cls._registry.get(market_key)
        if engine_cls is None:
            supported = ", ".join(cls.supported_markets())
            raise ValueError(f"不支持的市场 '{market}'，当前仅支持: {supported}")
        return engine_cls(config_path)