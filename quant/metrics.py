"""回测绩效指标。

所有指标都基于日频数据计算，默认一年 252 个交易日。夏普比率使用给定的
无风险利率（默认 0，学习时可以先忽略无风险利率）。权益曲线约定：
回测区间第一天的收盘净值为 1（或用户传入的任意起点），每日收益的第一项为 0。
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def _to_series(values, index: pd.Index) -> pd.Series:
    s = pd.Series(values)
    if not isinstance(s.index, pd.DatetimeIndex):
        s.index = pd.to_datetime(s.index)
    return s.astype(float).reindex(index)


def _annual_return_from_returns(returns: pd.Series, trading_days: int) -> float:
    if len(returns) == 0:
        return float("nan")
    growth = float(np.prod(1.0 + returns.to_numpy(dtype=float)))
    if growth <= 0:
        return float("nan")
    return growth ** (trading_days / len(returns)) - 1.0


def max_drawdown_stats(
    equity: pd.Series,
) -> tuple[float, pd.Timestamp | None, pd.Timestamp | None, pd.Timestamp | None]:
    """返回 (最大回撤, 峰值日, 谷值日, 修复日)。修复日不存在时为 None。"""
    equity = pd.Series(equity).dropna().astype(float)
    if equity.empty:
        return float("nan"), None, None, None
    running_max = equity.cummax()
    drawdown = equity / running_max - 1.0
    trough = drawdown.idxmin()
    mdd = float(drawdown.loc[trough])
    peak = equity.loc[:trough].idxmax()
    after = equity.loc[trough:]
    recovered = after[after >= equity.loc[peak]]
    recovery = recovered.index[0] if len(recovered) else None
    return mdd, peak, trough, recovery


def compute_metrics(
    daily_returns: pd.Series,
    equity: pd.Series,
    benchmark_returns: pd.Series | None = None,
    turnover: pd.Series | None = None,
    costs: pd.Series | None = None,
    trading_days: int = 252,
    risk_free_rate: float = 0.0,
) -> dict[str, float | pd.Timestamp | None]:
    """计算区间绩效。``daily_returns`` 第一项应为 0（首日无收益）。"""
    eq = pd.Series(equity).dropna().astype(float)
    if eq.empty:
        raise ValueError("equity 为空")
    if not isinstance(eq.index, pd.DatetimeIndex):
        eq.index = pd.to_datetime(eq.index)
    eq = eq.sort_index()

    ret_all = _to_series(daily_returns, eq.index)
    ret_all = ret_all.fillna(0.0)
    # 去掉首日（没有收益的占位 0）
    ret = ret_all.iloc[1:] if len(ret_all) > 1 else ret_all.iloc[0:0]
    n = len(ret)
    years = n / trading_days if trading_days > 0 else float("nan")

    total_return = float(eq.iloc[-1] / eq.iloc[0] - 1.0)
    annual_return = _annual_return_from_returns(ret, trading_days)
    annual_vol = float(ret.std(ddof=1) * math.sqrt(trading_days)) if n > 1 else float("nan")
    rf_daily = risk_free_rate / trading_days
    excess = ret - rf_daily
    if n > 1 and excess.std(ddof=1) > 0:
        sharpe = float(excess.mean() / excess.std(ddof=1) * math.sqrt(trading_days))
    else:
        sharpe = float("nan")
    mdd, mdd_peak, mdd_trough, mdd_recovery = max_drawdown_stats(eq)
    calmar = (
        float(annual_return / abs(mdd))
        if np.isfinite(mdd) and abs(mdd) > 1e-12 and np.isfinite(annual_return)
        else float("nan")
    )

    metrics: dict[str, float | pd.Timestamp | None] = {
        "start": eq.index[0],
        "end": eq.index[-1],
        "n_days": int(n),
        "final_equity": float(eq.iloc[-1] / eq.iloc[0]),
        "total_return": total_return,
        "annual_return": annual_return,
        "annual_volatility": annual_vol,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "max_drawdown_peak": mdd_peak,
        "max_drawdown_trough": mdd_trough,
        "max_drawdown_recovery": mdd_recovery,
        "calmar": calmar,
        "daily_win_rate": float((ret > 0).mean()) if n > 0 else float("nan"),
        "best_day": float(ret.max()) if n > 0 else float("nan"),
        "worst_day": float(ret.min()) if n > 0 else float("nan"),
    }

    if turnover is not None:
        to = _to_series(turnover, eq.index).fillna(0.0).iloc[1:]
        metrics["total_turnover_twosided"] = float(to.sum())
        metrics["annual_turnover_oneway"] = (
            float(to.sum() / 2.0 / years) if years and years > 0 else float("nan")
        )
    else:
        metrics["total_turnover_twosided"] = float("nan")
        metrics["annual_turnover_oneway"] = float("nan")

    if costs is not None:
        co = _to_series(costs, eq.index).fillna(0.0).iloc[1:]
        metrics["total_trading_cost"] = float(co.sum())
        metrics["annualized_trading_cost"] = (
            float(co.sum() / years) if years and years > 0 else float("nan")
        )
    else:
        metrics["total_trading_cost"] = float("nan")
        metrics["annualized_trading_cost"] = float("nan")

    if benchmark_returns is not None and len(ret) > 1:
        bench_all = pd.Series(benchmark_returns).astype(float)
        if not isinstance(bench_all.index, pd.DatetimeIndex):
            bench_all.index = pd.to_datetime(bench_all.index)
        bench = bench_all.reindex(ret.index).dropna()
        if len(bench) > 1:
            common = ret.reindex(bench.index)
            bench_curve = (1.0 + bench).cumprod()
            b_mdd, _, _, _ = max_drawdown_stats(bench_curve)
            b_vol = float(bench.std(ddof=1) * math.sqrt(trading_days))
            b_sharpe = (
                float(
                    (bench - rf_daily).mean()
                    / (bench - rf_daily).std(ddof=1)
                    * math.sqrt(trading_days)
                )
                if bench.std(ddof=1) > 0
                else float("nan")
            )
            var_b = float(bench.var(ddof=1))
            beta = (
                float(common.cov(bench) / var_b)
                if var_b > 1e-18
                else float("nan")
            )
            alpha = (
                float((common.mean() - beta * bench.mean()) * trading_days)
                if np.isfinite(beta)
                else float("nan")
            )
            diff = common - bench
            te = float(diff.std(ddof=1) * math.sqrt(trading_days))
            ir = (
                float(diff.mean() / diff.std(ddof=1) * math.sqrt(trading_days))
                if diff.std(ddof=1) > 0
                else float("nan")
            )
            metrics.update(
                {
                    "benchmark_total_return": float(bench_curve.iloc[-1] - 1.0),
                    "benchmark_annual_return": _annual_return_from_returns(bench, trading_days),
                    "benchmark_annual_volatility": b_vol,
                    "benchmark_sharpe": b_sharpe,
                    "benchmark_max_drawdown": b_mdd,
                    "excess_annual_return": float(
                        _annual_return_from_returns(common, trading_days)
                        - _annual_return_from_returns(bench, trading_days)
                    ),
                    "beta": beta,
                    "annual_alpha": alpha,
                    "tracking_error": te,
                    "information_ratio": ir,
                }
            )
    return metrics


__all__ = ["compute_metrics", "max_drawdown_stats"]
