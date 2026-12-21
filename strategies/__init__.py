"""示例策略包。目前包含双均线策略。"""
from .dual_ma import dual_ma_targets, rebalance_dates

__all__ = ["dual_ma_targets", "rebalance_dates"]
