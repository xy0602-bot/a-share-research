"""A 股日频、仅做多的权重型回测引擎。

本模块的目标是"把 A 股规则讲清楚"，而不是追求极致性能。几条核心约定：

1. **信号与成交**
   目标权重表的每一行表示"该日收盘后产生的目标组合"，引擎会在**下一交易日开盘**执行。
   例如：2024-01-05 收盘后给出目标权重，2024-01-08 开盘按目标调仓。

2. **定期调仓**
   整行都是 NaN 的日期表示"不调仓"；只要该行有任意非 NaN 值，就触发一次再平衡，
   未填写的股票视为目标权重 0。策略只需在周/月末填写一行，其余日期留空。

3. **T+1**
   每个交易日只在开盘调仓一次，买入的股票最早在下一交易日开盘才能卖出，
   因此天然满足 A 股 T+1。若未来加入日内多次调仓，需要额外冻结当日买入仓位。

4. **交易规则**
   * 停牌不能买卖；
   * 开盘价涨停不能买入，开盘价跌停不能卖出；
   * 涨跌停幅度：主板 10%，主板 ST 5%，创业板/科创板 20%，北交所 30%；
     创业板在 2020-08-24 之前为 10%；
   * 只做多、无杠杆，目标权重之和超过 1 时按比例缩放。

5. **价格与成本**
   * 信号和收益使用后复权价格，涨跌停判断使用未复权价格；
   * 成本包括佣金（双边、单笔最低 5 元）、印花税（仅卖出）、过户费（双边）和滑点；
   * 印花税 2023-08-28 前为 0.1%，之后为 0.05%；过户费 2022-04-29 前为 0.002%，
     之后为 0.001%（默认值，可在 BacktestConfig 中修改）。

6. **未模拟的细节**
   整手取整、新股上市前几日无涨跌幅限制、盘口撮合/成交量限制、分红到账时点、
   退市整理期等。详见 README 的"已知简化"。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252
_STAMP_DUTY_CHANGE = pd.Timestamp("2023-08-28")
_TRANSFER_FEE_CHANGE = pd.Timestamp("2022-04-29")
_CHINEXT_REFORM = pd.Timestamp("2020-08-24")
_EPS = 1e-9


# ---------------------------------------------------------------------------
# 配置与数据结构
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BacktestConfig:
    """回测参数与交易成本设置。"""

    initial_cash: float = 1_000_000.0
    commission_rate: float = 0.0003          # 佣金率（双边）
    min_commission: float = 5.0              # 单笔最低佣金（元）
    stamp_duty_rate_before_20230828: float = 0.001
    stamp_duty_rate_after_20230828: float = 0.0005
    transfer_fee_rate_before_20220429: float = 0.00002
    transfer_fee_rate_after_20220429: float = 0.00001
    slippage_rate: float = 0.0005            # 滑点/冲击成本（双边，按成交额）
    max_weight: float = 1.0                  # 单票目标权重上限

    def __post_init__(self) -> None:
        if self.initial_cash <= 0:
            raise ValueError("initial_cash 必须大于 0")
        if not (0 < self.max_weight <= 1):
            raise ValueError("max_weight 必须在 (0, 1] 之间")
        for name in (
            "commission_rate",
            "min_commission",
            "stamp_duty_rate_before_20230828",
            "stamp_duty_rate_after_20230828",
            "transfer_fee_rate_before_20220429",
            "transfer_fee_rate_after_20220429",
            "slippage_rate",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} 不能为负")


@dataclass
class MarketPanel:
    """对齐后的行情面板（index=交易日, columns=股票代码）。"""

    dates: pd.DatetimeIndex
    codes: list[str]
    adj_open: pd.DataFrame
    adj_close: pd.DataFrame
    raw_open: pd.DataFrame
    preclose: pd.DataFrame
    tradestatus: pd.DataFrame
    is_st: pd.DataFrame

    @property
    def tradable(self) -> pd.DataFrame:
        """当日是否可交易：正常交易、开盘价与复权价均有效。"""
        return (
            (self.tradestatus == 1)
            & self.raw_open.notna()
            & self.adj_open.notna()
            & self.adj_close.notna()
        )

    def slice(self, start=None, end=None) -> "MarketPanel":
        mask = np.ones(len(self.dates), dtype=bool)
        if start is not None:
            mask &= self.dates >= pd.Timestamp(start)
        if end is not None:
            mask &= self.dates <= pd.Timestamp(end)
        if not mask.any():
            raise ValueError(f"回测区间 {start} ~ {end} 内没有交易日")
        dates = self.dates[mask]

        def _cut(frame: pd.DataFrame) -> pd.DataFrame:
            return frame.loc[dates].copy()

        return MarketPanel(
            dates=dates,
            codes=list(self.codes),
            adj_open=_cut(self.adj_open),
            adj_close=_cut(self.adj_close),
            raw_open=_cut(self.raw_open),
            preclose=_cut(self.preclose),
            tradestatus=_cut(self.tradestatus),
            is_st=_cut(self.is_st),
        )


@dataclass
class BacktestResult:
    equity: pd.Series
    daily_return: pd.Series
    positions: pd.DataFrame
    cash_weight: pd.Series
    turnover: pd.Series
    cost: pd.Series
    trades: pd.DataFrame
    config: BacktestConfig
    warnings: list[str] = field(default_factory=list)

    @property
    def index(self) -> pd.DatetimeIndex:
        return self.equity.index

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "equity": self.equity,
                "daily_return": self.daily_return,
                "turnover": self.turnover,
                "cost_fraction": self.cost,
                "cash_weight": self.cash_weight,
                "n_positions": (self.positions > 1e-6).sum(axis=1),
            }
        )


# ---------------------------------------------------------------------------
# 行情面板准备
# ---------------------------------------------------------------------------

_PANEL_REQUIRED = [
    "date", "code", "open", "preclose", "tradestatus", "is_st",
    "adj_open", "adj_close",
]


def prepare_panel(
    long: pd.DataFrame,
    start: str | None = None,
    end: str | None = None,
) -> MarketPanel:
    """把长表行情整理成对齐的宽表面板。

    停牌/无行情的日期里，复权开盘价用前一日复权收盘价代替（估值不变），
    所以开盘到收盘的收益为 0；恢复正常交易时再用真实开盘价计算隔夜跳空。
    """
    missing = [c for c in _PANEL_REQUIRED if c not in long.columns]
    if missing:
        raise ValueError(f"行情数据缺少列: {missing}")
    df = long.copy()
    df["date"] = pd.to_datetime(df["date"])
    if start is not None:
        df = df[df["date"] >= pd.Timestamp(start)]
    if end is not None:
        df = df[df["date"] <= pd.Timestamp(end)]
    if df.empty:
        raise ValueError("行情面板为空")
    df["code"] = df["code"].astype(str)

    dates = pd.DatetimeIndex(sorted(df["date"].unique()), name="date")
    codes = sorted(df["code"].unique().tolist())

    def _pivot(col: str) -> pd.DataFrame:
        p = df.pivot_table(index="date", columns="code", values=col, aggfunc="last")
        return p.reindex(index=dates, columns=codes)

    adj_close = _pivot("adj_close").astype(float).ffill()
    adj_open_raw = _pivot("adj_open").astype(float)
    raw_open = _pivot("open").astype(float)
    preclose = _pivot("preclose").astype(float).ffill()
    tradestatus = _pivot("tradestatus").fillna(0)
    is_st = _pivot("is_st").fillna(0)

    prev_close = adj_close.shift(1)
    not_trading = (tradestatus != 1) | adj_open_raw.isna() | adj_close.isna()
    # 先把停牌日的开盘价设为前收盘价，保证估值连续
    adj_open = adj_open_raw.mask(not_trading, prev_close)
    # 第一行就停牌（没有前收盘）时至少用当日收盘估值
    adj_open = adj_open.mask(adj_open.isna(), adj_close)

    return MarketPanel(
        dates=dates,
        codes=codes,
        adj_open=adj_open.astype(float),
        adj_close=adj_close.astype(float),
        raw_open=raw_open,
        preclose=preclose,
        tradestatus=tradestatus,
        is_st=is_st,
    )


# ---------------------------------------------------------------------------
# 涨跌停与成本
# ---------------------------------------------------------------------------

def price_limit_pct_array(panel: MarketPanel) -> np.ndarray:
    """返回 shape=(交易日, 股票) 的涨跌幅限制比例矩阵。"""
    dates = panel.dates
    codes = panel.codes
    n, m = len(dates), len(codes)
    pct = np.full((n, m), 0.10, dtype=float)
    st = panel.is_st.fillna(0).to_numpy(dtype=float)
    before_reform = np.asarray(dates < _CHINEXT_REFORM)

    for j, raw_code in enumerate(codes):
        code = str(raw_code)
        if code.startswith("bj."):
            pct[:, j] = 0.30
        elif code.startswith(("sh.688", "sh.689")):
            pct[:, j] = 0.20
        elif code.startswith(("sz.300", "sz.301")):
            # 2020-08-24 创业板注册制改革：涨跌幅限制从 10% 提高到 20%；
            # 改革前创业板 ST 股票仍为 5%，改革后（含 ST）统一为 20%。
            pct[:, j] = np.where(
                before_reform,
                np.where(st[:, j] == 1, 0.05, 0.10),
                0.20,
            )
        else:
            # 主板（含中小板）及未知板块：ST 5%，否则 10%
            pct[:, j] = np.where(st[:, j] == 1, 0.05, 0.10)
    return pct


def _trade_masks(panel: MarketPanel) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    status = panel.tradestatus.to_numpy(dtype=float)
    raw_open = panel.raw_open.to_numpy(dtype=float)
    adj_open = panel.adj_open.to_numpy(dtype=float)
    adj_close = panel.adj_close.to_numpy(dtype=float)
    preclose = panel.preclose.to_numpy(dtype=float)

    tradable = (
        (status == 1)
        & np.isfinite(raw_open)
        & np.isfinite(adj_open)
        & np.isfinite(adj_close)
    )

    pct = price_limit_pct_array(panel)
    # A 股涨跌停价按前收盘价计算，四舍五入到分
    limit_up = np.floor(preclose * (1.0 + pct) * 100.0 + 0.5) / 100.0
    limit_down = np.floor(preclose * (1.0 - pct) * 100.0 + 0.5) / 100.0
    has_limit = np.isfinite(preclose) & np.isfinite(limit_up) & np.isfinite(limit_down)

    can_buy = tradable & (~has_limit | (raw_open < limit_up - 1e-6))
    can_sell = tradable & (~has_limit | (raw_open > limit_down + 1e-6))
    return tradable, can_buy, can_sell


def _stamp_duty_rate(date: pd.Timestamp, config: BacktestConfig) -> float:
    return (
        config.stamp_duty_rate_before_20230828
        if date < _STAMP_DUTY_CHANGE
        else config.stamp_duty_rate_after_20230828
    )


def _transfer_fee_rate(date: pd.Timestamp, config: BacktestConfig) -> float:
    return (
        config.transfer_fee_rate_before_20220429
        if date < _TRANSFER_FEE_CHANGE
        else config.transfer_fee_rate_after_20220429
    )


# ---------------------------------------------------------------------------
# 主回测循环
# ---------------------------------------------------------------------------

def run_backtest(
    panel: MarketPanel,
    targets: pd.DataFrame,
    config: BacktestConfig | None = None,
    start: str | None = None,
    end: str | None = None,
) -> BacktestResult:
    """执行回测。

    Parameters
    ----------
    panel : MarketPanel
        全量行情面板（建议先下载足够长的历史数据，供均线等指标预热）。
    targets : DataFrame
        目标权重，index 为信号日期，columns 为股票代码。
        * 行内全为 NaN：该日不调仓；
        * 行内任意非 NaN：触发再平衡，NaN 视为 0；
        * 日期 t 的目标在 t+1 个交易日开盘执行。
    config : BacktestConfig, optional
    start, end : str, optional
        回测区间（在面板上切片，区间第一天收盘净值 = 1、空仓起步）。
    """
    config = config or BacktestConfig()
    if not isinstance(targets, pd.DataFrame):
        targets = pd.DataFrame(targets)
    if targets.index.has_duplicates:
        raise ValueError("targets 的日期索引不能重复")

    if start is not None or end is not None:
        panel = panel.slice(start, end)

    dates = panel.dates
    codes = list(panel.codes)
    n, m = len(dates), len(codes)
    warnings_list: list[str] = []

    extra_cols = [str(c) for c in targets.columns if c not in codes]
    if extra_cols:
        warnings_list.append(
            "目标权重包含行情面板中不存在的代码，已忽略: " + ", ".join(extra_cols[:10])
            + (" ..." if len(extra_cols) > 10 else "")
        )

    target_index = pd.to_datetime(targets.index)
    tgt = (
        targets.copy()
        .set_axis(target_index, axis=0)
        .reindex(index=dates, columns=codes)
        .to_numpy(dtype=float, copy=True)
    )
    tgt[~np.isfinite(tgt)] = np.nan
    has_target = np.isfinite(tgt).any(axis=1)

    _tradable, can_buy, can_sell = _trade_masks(panel)
    adj_open = panel.adj_open.to_numpy(dtype=float)
    adj_close = panel.adj_close.to_numpy(dtype=float)

    # 隔夜收益（前收 -> 今开）与日内收益（今开 -> 今收）
    prev_adj_close = np.full_like(adj_close, np.nan)
    prev_adj_close[1:] = adj_close[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        r_over = adj_open / prev_adj_close - 1.0
        r_intraday = adj_close / adj_open - 1.0

    # 没有前收盘（新股首日）不产生隔夜收益；停牌/无行情日不产生日内收益
    r_over = np.where(np.isfinite(r_over), r_over, 0.0)
    tradable = panel.tradable.to_numpy(dtype=bool)
    r_intraday = np.where(
        tradable & np.isfinite(r_intraday), r_intraday, 0.0
    )

    equity = np.ones(n, dtype=float)
    daily_return = np.zeros(n, dtype=float)
    positions = np.zeros((n, m), dtype=float)
    cash_weights = np.zeros(n, dtype=float)
    cash_weights[0] = 1.0
    turnover = np.zeros(n, dtype=float)
    cost_fraction = np.zeros(n, dtype=float)
    trades: list[dict] = []

    h = np.zeros(m, dtype=float)     # 上一交易日收盘后的持仓权重
    cash_w = 1.0                     # 上一交易日收盘后的现金权重
    warned_sum = False
    warned_negative = False
    warn_max_weight = False

    for i in range(1, n):
        date = dates[i]
        growth_over = 1.0 + float(h @ r_over[i])
        if not np.isfinite(growth_over) or growth_over <= 0:
            raise RuntimeError(f"{date.date()} 隔夜净值因子异常: {growth_over}")
        value_open = config.initial_cash * equity[i - 1] * growth_over

        # 以开盘价值计算的调仓前权重
        w_pre = h * (1.0 + r_over[i]) / growth_over
        cash_pre = cash_w / growth_over

        w_after = w_pre.copy()
        cash_after = cash_pre
        cost_rate_today = 0.0

        if has_target[i - 1]:
            raw_target = tgt[i - 1].copy()
            if np.any(raw_target < 0):
                if not warned_negative:
                    warnings_list.append("目标权重含负值，已截断为 0（仅支持做多）。")
                    warned_negative = True
                raw_target = np.clip(raw_target, 0.0, None)

            target = np.nan_to_num(raw_target, nan=0.0)
            if config.max_weight < 1.0:
                if np.any(target > config.max_weight + _EPS):
                    warn_max_weight = True
                target = np.minimum(target, config.max_weight)
            total_target = float(target.sum())
            if total_target > 1.0 + _EPS:
                if not warned_sum:
                    warnings_list.append(
                        "目标权重之和大于 1，已按比例缩放到 1（不加杠杆）。"
                    )
                    warned_sum = True
                target = target / total_target

            # 不能买/不能卖的股票保持原有权重
            buy_desired = np.where(
                (target > w_pre) & can_buy[i], target - w_pre, 0.0
            )
            sell_desired = np.where(
                (target < w_pre) & can_sell[i], w_pre - target, 0.0
            )
            # 先卖后买；可用现金不足时按比例缩减买单
            cash_available = cash_pre + float(sell_desired.sum())
            total_buy_desired = float(buy_desired.sum())
            if total_buy_desired > _EPS:
                scale = min(1.0, max(0.0, cash_available) / total_buy_desired)
            else:
                scale = 0.0
            buys = buy_desired * scale
            sells = sell_desired

            w_after = w_pre - sells + buys
            w_after = np.clip(w_after, 0.0, None)
            weight_sum = float(w_after.sum())
            if weight_sum > 1.0:
                w_after = w_after / weight_sum
            cash_after = max(0.0, 1.0 - float(w_after.sum()))

            delta_w = buys - sells
            buy_w = float(buys.sum())
            sell_w = float(sells.sum())
            buy_yuan = buy_w * value_open
            sell_yuan = sell_w * value_open
            traded_yuan = np.abs(delta_w) * value_open

            if config.commission_rate > 0:
                commission = float(
                    np.where(
                        traded_yuan > 1e-9,
                        np.maximum(
                            traded_yuan * config.commission_rate, config.min_commission
                        ),
                        0.0,
                    ).sum()
                )
            else:
                # 佣金率为 0 时视为零佣金，不再触发最低 5 元
                commission = 0.0
            stamp = sell_yuan * _stamp_duty_rate(date, config)
            transfer = (buy_yuan + sell_yuan) * _transfer_fee_rate(date, config)
            slippage = (buy_yuan + sell_yuan) * config.slippage_rate
            total_cost = commission + stamp + transfer + slippage
            cost_rate_today = total_cost / value_open if value_open > 0 else 0.0

            turnover[i] = buy_w + sell_w
            for j in np.flatnonzero(np.abs(delta_w) > 1e-12):
                trades.append(
                    {
                        "date": date,
                        "code": codes[j],
                        "side": "buy" if delta_w[j] > 0 else "sell",
                        "delta_weight": float(delta_w[j]),
                        "value": float(abs(delta_w[j]) * value_open),
                    }
                )

        growth_intraday = 1.0 + float(w_after @ r_intraday[i])
        if not np.isfinite(growth_intraday) or growth_intraday <= 0:
            raise RuntimeError(f"{date.date()} 日内净值因子异常: {growth_intraday}")
        if cost_rate_today >= 1.0:
            raise RuntimeError(f"{date.date()} 交易成本超过组合净值")

        growth = growth_over * (1.0 - cost_rate_today) * growth_intraday
        equity[i] = equity[i - 1] * growth
        daily_return[i] = growth - 1.0
        cost_fraction[i] = cost_rate_today

        # 收盘后的权重（随价格漂移）
        h = w_after * (1.0 + r_intraday[i]) / growth_intraday
        cash_w = cash_after / growth_intraday
        positions[i] = h
        cash_weights[i] = cash_w

    if warn_max_weight:
        warnings_list.append(
            f"目标权重超过单票上限 {config.max_weight:.2%}，已截断（超出部分留在现金）。"
        )

    idx = dates
    equity_s = pd.Series(equity, index=idx, name="equity")
    daily_ret_s = pd.Series(daily_return, index=idx, name="daily_return")
    cash_s = pd.Series(cash_weights, index=idx, name="cash_weight")
    turnover_s = pd.Series(turnover, index=idx, name="turnover")
    cost_s = pd.Series(cost_fraction, index=idx, name="cost_fraction")
    positions_df = pd.DataFrame(positions, index=idx, columns=codes)
    trades_df = pd.DataFrame(
        trades, columns=["date", "code", "side", "delta_weight", "value"]
    )

    return BacktestResult(
        equity=equity_s,
        daily_return=daily_ret_s,
        positions=positions_df,
        cash_weight=cash_s,
        turnover=turnover_s,
        cost=cost_s,
        trades=trades_df,
        config=config,
        warnings=warnings_list,
    )


__all__ = [
    "BacktestConfig",
    "MarketPanel",
    "BacktestResult",
    "prepare_panel",
    "price_limit_pct_array",
    "run_backtest",
]
