"""未来收益的蒙特卡洛情景模拟（课程演示用途）。

方法非常朴素、透明：

1. 取回测得到的**策略日收益序列**（已扣除交易成本）；
2. 假设未来每一天的收益都独立地来自这段历史日收益的经验分布——
   也就是"有放回地随机抽取"；
3. 抽取 ``horizon_days``（默认 5 × 252 = 1260 个交易日）组成一条未来路径；
4. 重复 ``n_paths`` 次，统计 5 年累计收益与逐年路径的分位数。

它不是价格预测模型，也不是对未来的真实预测：历史收益的均值、波动、相关性、
市场结构都会变化，而 bootstrap 假设它们保持不变。请把输出当作"情景推演"。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252
DEFAULT_HORIZON_DAYS = 5 * TRADING_DAYS_PER_YEAR
DEFAULT_N_PATHS = 3000
DEFAULT_SEED = 42

_CURVE_PERCENTILES = (5, 10, 25, 50, 75, 90, 95)
_CURVE_COLUMNS = ["p05", "p10", "p25", "p50", "p75", "p90", "p95"]


@dataclass
class ForecastResult:
    """5 年（或任意 horizon）收益模拟的结果。"""

    horizon_days: int
    n_paths: int
    seed: int
    summary: dict[str, float]
    curve: pd.DataFrame
    """index 为 step=0..horizon_days，列为 p05..p95；数值是相对初始净值 1 的倍数。"""


def _annualize(growth: float, horizon_days: int, trading_days: int = TRADING_DAYS_PER_YEAR) -> float:
    """把一段累计增长倍数换算成年化收益率。"""
    if not np.isfinite(growth) or growth <= 0:
        return -1.0
    return float(growth ** (trading_days / horizon_days) - 1.0)


def monte_carlo_forecast(
    daily_returns: pd.Series | np.ndarray,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    n_paths: int = DEFAULT_N_PATHS,
    seed: int = DEFAULT_SEED,
    trading_days: int = TRADING_DAYS_PER_YEAR,
) -> ForecastResult:
    """对策略日收益做 i.i.d. bootstrap，得到未来收益的分位数情景。

    Parameters
    ----------
    daily_returns : Series 或一维数组
        回测得到的每日策略收益率（小数，例如 0.01 表示 +1%）。
    horizon_days : int
        模拟的未来交易日数，默认 5 年 = 1260 天。
    n_paths : int
        模拟路径数，默认 3000。
    seed : int
        随机种子，相同输入与种子结果可复现。
    trading_days : int
        年化换算用的年交易日数，默认 252。

    Returns
    -------
    ForecastResult
    """
    if isinstance(daily_returns, pd.Series):
        values = pd.to_numeric(daily_returns, errors="coerce").to_numpy(dtype=float)
    else:
        values = np.asarray(daily_returns, dtype=float).reshape(-1)
    values = values[np.isfinite(values)]
    if len(values) < 2:
        raise ValueError("至少需要 2 个有效的日收益观测值")
    if len(values) and np.any(values <= -1.0):
        raise ValueError("日收益率必须大于 -100%")
    if int(horizon_days) != horizon_days or horizon_days <= 0:
        raise ValueError("horizon_days 必须为正整数")
    if int(n_paths) != n_paths or n_paths <= 0:
        raise ValueError("n_paths 必须为正整数")
    if int(trading_days) != trading_days or trading_days <= 0:
        raise ValueError("trading_days 必须为正整数")
    horizon_days = int(horizon_days)
    n_paths = int(n_paths)
    trading_days = int(trading_days)
    if horizon_days > 100_000 or n_paths > 200_000:
        raise ValueError("模拟规模过大，请减小 horizon_days 或 n_paths")

    rng = np.random.default_rng(seed)
    # 有放回抽样：每一行是一条未来路径的每日收益
    sampled_idx = rng.integers(0, len(values), size=(n_paths, horizon_days), dtype=np.int32)
    simulated = values[sampled_idx]
    np.add(simulated, 1.0, out=simulated)
    growth = np.cumprod(simulated, axis=1)
    del simulated, sampled_idx

    # 在 step=0 处补上初始净值 1，方便画扇形图
    curve_values = np.concatenate(
        [np.ones((n_paths, 1), dtype=float), growth], axis=1
    )
    percentile_values = np.percentile(
        curve_values, _CURVE_PERCENTILES, axis=0
    )  # shape=(7, horizon+1)
    del curve_values

    curve = pd.DataFrame(
        percentile_values.T,
        index=pd.RangeIndex(0, horizon_days + 1, name="step"),
        columns=_CURVE_COLUMNS,
    )

    terminal_returns = growth[:, -1] - 1.0
    terminal_growth = growth[:, -1]
    del growth

    p05, p10, p25, p50, p75, p90, p95 = np.percentile(
        terminal_returns, _CURVE_PERCENTILES
    )
    summary: dict[str, float] = {
        "horizon_years": float(horizon_days / trading_days),
        "n_observations": int(len(values)),
        "p05_cumulative_return": float(p05),
        "p10_cumulative_return": float(p10),
        "p25_cumulative_return": float(p25),
        "p50_cumulative_return": float(p50),
        "p75_cumulative_return": float(p75),
        "p90_cumulative_return": float(p90),
        "p95_cumulative_return": float(p95),
        "p10_annualized_return": _annualize(1.0 + p10, horizon_days, trading_days),
        "p50_annualized_return": _annualize(1.0 + p50, horizon_days, trading_days),
        "p90_annualized_return": _annualize(1.0 + p90, horizon_days, trading_days),
        "expected_cumulative_return": float(terminal_returns.mean()),
        "median_cumulative_return": float(p50),
        "probability_positive": float((terminal_returns > 0.0).mean()),
        "probability_loss_gt_20pct": float((terminal_returns < -0.2).mean()),
        "observed_daily_mean": float(values.mean()),
        "observed_daily_volatility": float(values.std(ddof=1)),
    }

    return ForecastResult(
        horizon_days=horizon_days,
        n_paths=n_paths,
        seed=int(seed),
        summary=summary,
        curve=curve,
    )


__all__ = [
    "ForecastResult",
    "monte_carlo_forecast",
    "DEFAULT_HORIZON_DAYS",
    "DEFAULT_N_PATHS",
    "DEFAULT_SEED",
    "TRADING_DAYS_PER_YEAR",
]
