"""示例策略：双均线趋势 + 动量筛选（A 股、仅做多、等权）。

逻辑
----
每个调仓日（默认每周最后一个交易日）收盘后：

1. 对每只股票用**后复权收盘价**计算 fast_window 日与 slow_window 日移动平均；
2. 只保留 ``fast_ma > slow_ma``（且均线已可计算）的股票；
3. 默认剔除 ST 股票和当日停牌的股票；
4. 在剩余股票中按过去 ``momentum_lookback`` 日涨跌幅从高到低排序，取前 ``top_n`` 只；
5. 对入选股票等权配置，总仓位 100%（1/n 权重）；没有入选股票时目标为全现金。

引擎会在**下一交易日开盘**执行目标权重，因此这里使用的都是调仓日收盘时
已经知道的信息，不包含未来函数。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rebalance_dates(index: pd.DatetimeIndex, freq: str = "W") -> pd.DatetimeIndex:
    """返回调仓信号日：D=每日，W=每周最后一个交易日，M=每月最后一个交易日。"""
    if not isinstance(index, pd.DatetimeIndex):
        index = pd.DatetimeIndex(pd.to_datetime(index))
    freq = str(freq).upper()
    if freq in ("D", "DAILY"):
        return index
    s = pd.Series(index=index, data=index.values)
    if freq in ("W", "WEEKLY"):
        iso = index.isocalendar()
        keys = (
            iso["year"].astype(str)
            + "-"
            + iso["week"].astype(str).str.zfill(2)
        )
        return pd.DatetimeIndex(s.groupby(np.asarray(keys)).max().sort_values().to_numpy())
    if freq in ("M", "MONTHLY"):
        periods = index.to_period("M")
        return pd.DatetimeIndex(s.groupby(np.asarray(periods)).max().sort_values().to_numpy())
    raise ValueError(f"不支持的调仓频率: {freq!r}（可选 D / W / M）")


def dual_ma_targets(
    prices: pd.DataFrame,
    fast_window: int = 20,
    slow_window: int = 60,
    top_n: int = 5,
    momentum_lookback: int = 20,
    rebalance: str = "W",
    tradestatus: pd.DataFrame | None = None,
    is_st: pd.DataFrame | None = None,
    exclude_st: bool = True,
) -> pd.DataFrame:
    """生成双均线策略的目标权重表。

    Parameters
    ----------
    prices : DataFrame
        后复权收盘价，index=交易日，columns=股票代码。
    fast_window, slow_window : int
        短/长均线窗口（交易日）。
    top_n : int
        目标持仓数量。入选股票等权，权重合计为 1；若引擎因停牌/涨跌停无法卖出
        旧持仓，实际持仓数可能暂时超过 top_n。
    momentum_lookback : int
        动量排序窗口（交易日）；设为 0 表示不排序，直接取均线条件满足的前 top_n 只。
    rebalance : {'D', 'W', 'M'}
        调仓信号频率（信号在期末收盘产生，下一交易日开盘执行）。
    tradestatus : DataFrame, optional
        与 prices 对齐的 1/0 交易状态；传入后信号日停牌的股票会被剔除。
    is_st : DataFrame, optional
        与 prices 对齐的 1/0 ST 标记；``exclude_st=True`` 时剔除 ST 股票。
    exclude_st : bool
        是否剔除 ST 股票。

    Returns
    -------
    DataFrame
        只包含日期索引和股票代码列。**只有调仓日所在行有数值**，
        其余行全部为 NaN（引擎约定：整行 NaN 表示不调仓）。
    """
    if fast_window <= 0 or slow_window <= 0:
        raise ValueError("均线窗口必须为正整数")
    if fast_window >= slow_window:
        raise ValueError("fast_window 必须小于 slow_window")
    if top_n <= 0:
        raise ValueError("top_n 必须为正整数")
    if momentum_lookback < 0:
        raise ValueError("momentum_lookback 不能为负")

    if not isinstance(prices.index, pd.DatetimeIndex):
        prices = prices.copy()
        prices.index = pd.to_datetime(prices.index)
    prices = prices.sort_index()

    fast_ma = prices.rolling(fast_window, min_periods=fast_window).mean()
    slow_ma = prices.rolling(slow_window, min_periods=slow_window).mean()
    eligible = (fast_ma > slow_ma) & slow_ma.notna() & prices.notna()

    if exclude_st and is_st is not None:
        st = is_st.reindex_like(prices).fillna(0).to_numpy() == 1
        eligible = eligible & ~st
    if tradestatus is not None:
        ts = tradestatus.reindex_like(prices).fillna(0).to_numpy() == 1
        eligible = eligible & ts

    if momentum_lookback > 0:
        momentum = prices.pct_change(momentum_lookback)
    else:
        momentum = None

    targets = pd.DataFrame(
        np.nan,
        index=prices.index,
        columns=prices.columns,
        dtype=float,
    )

    for dt in rebalance_dates(prices.index, rebalance):
        candidates = eligible.loc[dt]
        candidates = candidates[candidates].index
        if momentum is not None and len(candidates) > 0:
            scores = (
                momentum.loc[dt]
                .reindex(candidates)
                .dropna()
                .sort_values(ascending=False, kind="mergesort")
            )
            selected = list(scores.index[:top_n])
        else:
            selected = list(candidates[:top_n])

        targets.loc[dt, :] = 0.0
        if selected:
            targets.loc[dt, selected] = 1.0 / len(selected)

    return targets


__all__ = ["dual_ma_targets", "rebalance_dates"]
