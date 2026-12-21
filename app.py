"""Streamlit 单页应用：A 股量化回测 + 未来 5 年收益模拟。

金融工程课程作业 · 仅供学习演示，不构成投资建议。

本地启动（项目根目录）::

    streamlit run app.py

部署到 Streamlit Community Cloud 时，把本文件作为主入口文件（Main file path）即可。
"""
from __future__ import annotations

import html
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for _candidate in (ROOT, ROOT / ".pylibs"):
    if _candidate.exists() and str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from quant.backtest import BacktestConfig, prepare_panel, run_backtest
from quant.data import load_benchmark, load_daily
from quant.forecast import TRADING_DAYS_PER_YEAR, monte_carlo_forecast
from quant.metrics import compute_metrics
from strategies.dual_ma import dual_ma_targets

# ---------------------------------------------------------------------------
# 常量与页面配置
# ---------------------------------------------------------------------------

DATA_DIR = ROOT / "data" / "daily"
BENCHMARK_PATH = ROOT / "data" / "benchmark" / "sh.000300.parquet"
UNIVERSE_PATH = ROOT / "data" / "universe.csv"

HORIZON_YEARS = 5
HORIZON_DAYS = HORIZON_YEARS * TRADING_DAYS_PER_YEAR  # 1260
FORECAST_PATHS = 3000
FORECAST_SEED = 42
MIN_FORECAST_OBS = 60

BENCHMARK_NAME = "沪深300（价格指数）"
PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}
REBALANCE_LABELS = {"每周": "W", "每月": "M", "每日": "D"}

BLUE = "#2563eb"
BLUE_DARK = "#1d4ed8"
SLATE = "#94a3b8"
ROSE = "#e11d48"
EMERALD = "#059669"

st.set_page_config(
    page_title="A股量化回测与5年收益模拟",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# 页面样式与静态文案
# ---------------------------------------------------------------------------

_CSS = """
<style>
  .stApp {
    background:
      radial-gradient(1100px 420px at 88% -8%, rgba(37, 99, 235, 0.13), transparent 60%),
      linear-gradient(180deg, #f6f8ff 0%, #eef3fb 42%, #f8fafc 100%);
  }
  .block-container { max-width: 1280px; padding-top: 1.4rem; padding-bottom: 2.5rem; }
  section[data-testid="stSidebar"] { background: #ffffff; border-right: 1px solid #e2e8f0; }
  .hero {
    position: relative; overflow: hidden;
    background:
      radial-gradient(680px 280px at 92% 0%, rgba(96, 165, 250, 0.42), transparent 65%),
      linear-gradient(135deg, #0b1b3a 0%, #15357a 55%, #2563eb 100%);
    color: #ffffff; border-radius: 24px; padding: 34px 38px 30px;
    margin: 0 0 18px 0;
    box-shadow: 0 18px 45px rgba(30, 64, 175, 0.22);
  }
  .hero-kicker { color: #bfdbfe; font-size: 0.78rem; letter-spacing: 0.14em; font-weight: 600; }
  .hero h1 {
    color: #ffffff; font-size: 2.3rem; line-height: 1.22; font-weight: 800;
    letter-spacing: -0.02em; margin: 8px 0 10px 0; padding: 0;
  }
  .hero-lead { color: #dbeafe; font-size: 1.02rem; line-height: 1.7; max-width: 840px; margin: 0 0 16px 0; }
  .hero-tags { display: flex; flex-wrap: wrap; gap: 8px; }
  .hero-tags span {
    display: inline-block; padding: 5px 12px; border-radius: 999px;
    background: rgba(255, 255, 255, 0.11); border: 1px solid rgba(255, 255, 255, 0.2);
    color: #eff6ff; font-size: 0.78rem; white-space: nowrap;
  }
  .chip-row { display: flex; flex-wrap: wrap; gap: 8px; margin: 2px 0 6px 0; }
  .chip {
    display: inline-flex; align-items: center; gap: 6px;
    background: #eef2ff; color: #3730a3; border: 1px solid #e0e7ff;
    border-radius: 999px; padding: 5px 12px; font-size: 0.8rem;
  }
  .chip b { font-weight: 600; color: #4338ca; }
  .section-head { display: flex; align-items: center; gap: 10px; margin: 30px 0 4px 0; }
  .section-num {
    display: inline-flex; align-items: center; justify-content: center;
    width: 34px; height: 34px; border-radius: 10px;
    background: #dbeafe; color: #1d4ed8; font-size: 0.82rem; font-weight: 800;
  }
  .section-head h2 { color: #0f172a; font-size: 1.36rem; font-weight: 800; margin: 0; padding: 0; }
  .section-sub { color: #64748b; font-size: 0.88rem; margin: 0 0 12px 44px; line-height: 1.65; }
  .stat-card {
    background: rgba(255, 255, 255, 0.94); border: 1px solid #e2e8f0;
    border-top: 3px solid #2563eb; border-radius: 16px;
    padding: 15px 17px 13px 17px; min-height: 122px; height: 100%;
    margin-bottom: 12px; box-shadow: 0 5px 16px rgba(15, 23, 42, 0.045);
  }
  .stat-card.accent-blue { border-top-color: #2563eb; }
  .stat-card.accent-emerald { border-top-color: #059669; }
  .stat-card.accent-rose { border-top-color: #e11d48; }
  .stat-card.accent-violet { border-top-color: #7c3aed; }
  .stat-card.accent-amber { border-top-color: #d97706; }
  .stat-card.accent-cyan { border-top-color: #0891b2; }
  .stat-card.accent-slate { border-top-color: #64748b; }
  .stat-label { color: #64748b; font-size: 0.78rem; font-weight: 600; letter-spacing: 0.01em; }
  .stat-value {
    color: #0f172a; font-size: 1.58rem; line-height: 1.35; font-weight: 800;
    letter-spacing: -0.02em; margin-top: 2px; font-variant-numeric: tabular-nums;
  }
  .stat-note { color: #94a3b8; font-size: 0.75rem; line-height: 1.45; margin-top: 4px; }
  .chart-title { color: #1e293b; font-size: 0.92rem; font-weight: 700; margin: 2px 0 0 2px; }
  .forecast-meta {
    color: #475569; background: #eff6ff; border: 1px solid #dbeafe;
    border-radius: 12px; padding: 10px 14px; font-size: 0.82rem;
    line-height: 1.7; margin: 2px 0 12px 0;
  }
  .side-title { color: #0f172a; font-size: 1.12rem; font-weight: 800; margin: 0 0 2px 0; }
  .side-note { color: #64748b; font-size: 0.76rem; line-height: 1.65; margin-top: 4px; }
  .side-warning {
    background: #fff7ed; border: 1px solid #fed7aa; color: #9a3412;
    border-radius: 10px; padding: 9px 11px; font-size: 0.76rem; line-height: 1.55; margin-top: 10px;
  }
  .disclaimer {
    background: #fff7ed; border: 1px solid #fed7aa; color: #7c2d12;
    border-radius: 16px; padding: 16px 20px; margin-top: 22px;
    font-size: 0.84rem; line-height: 1.75;
  }
  .footer { color: #94a3b8; font-size: 0.76rem; text-align: center; margin: 14px 0 0 0; line-height: 1.7; }
  div[data-testid="stVerticalBlockBorderWrapper"] {
    background: rgba(255, 255, 255, 0.86); border-color: #e2e8f0; border-radius: 18px;
  }
  .stDataFrame { border-radius: 12px; }
  @media (max-width: 760px) {
    .hero { padding: 24px 20px 22px; border-radius: 18px; }
    .hero h1 { font-size: 1.72rem; }
    .block-container { padding-left: 0.8rem; padding-right: 0.8rem; }
    .section-sub { margin-left: 0; }
    .stat-value { font-size: 1.35rem; }
  }
</style>
"""

_HERO_HTML = """
<div class="hero">
  <div class="hero-kicker">金融工程课程作业 · 量化投研演示平台</div>
  <h1>A 股量化回测 与 未来 5 年收益模拟</h1>
  <p class="hero-lead">
    选择 A 股股票与双均线策略参数，查看历史回测表现；
    再把策略的历史日收益做有放回抽样，推演未来 5 年的收益分布。
  </p>
  <div class="hero-tags">
    <span>T+1 · 涨跌停 · 停牌规则</span>
    <span>佣金 / 印花税 / 过户费 / 滑点</span>
    <span>蒙特卡洛 3,000 条路径 × 1,260 个交易日</span>
    <span>仅课程演示 · 不构成投资建议</span>
  </div>
</div>
"""

# ---------------------------------------------------------------------------
# 数据加载（带缓存）
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def _load_panel():
    return prepare_panel(load_daily(DATA_DIR))


@st.cache_data(show_spinner=False)
def _load_benchmark():
    return load_benchmark(BENCHMARK_PATH)


@st.cache_data(show_spinner=False)
def _load_names() -> dict[str, str]:
    names_df = pd.read_csv(UNIVERSE_PATH, encoding="utf-8-sig")
    return {
        str(row.code): "" if pd.isna(row.name) else str(row.name)
        for row in names_df.itertuples(index=False)
    }


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _pct(value, digits: int = 2, signed: bool = False) -> str:
    if value is None or not pd.notna(value):
        return "—"
    return f"{float(value) * 100:+.{digits}f}%" if signed else f"{float(value) * 100:.{digits}f}%"


def _num(value, digits: int = 2) -> str:
    if value is None or not pd.notna(value):
        return "—"
    return f"{float(value):.{digits}f}"


def _date(value) -> str:
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def _stat_card(label: str, value: str, note: str = "", accent: str = "blue") -> str:
    return (
        f'<div class="stat-card accent-{accent}">'
        f'<div class="stat-label">{html.escape(label)}</div>'
        f'<div class="stat-value">{html.escape(value)}</div>'
        f'<div class="stat-note">{html.escape(note)}</div>'
        "</div>"
    )


def _render_cards(cards: list[dict]) -> None:
    cols = st.columns(len(cards))
    for col, card in zip(cols, cards):
        with col:
            st.markdown(
                _stat_card(
                    card["label"],
                    card["value"],
                    card.get("note", ""),
                    card.get("accent", "blue"),
                ),
                unsafe_allow_html=True,
            )


def _align_benchmark_returns(bench: pd.DataFrame, index: pd.DatetimeIndex) -> pd.Series:
    ret = pd.Series(bench["ret"]).astype(float).reindex(index)
    if len(ret):
        ret.iloc[0] = 0.0
    return ret.fillna(0.0)


def _forecast_date_index(last_date: pd.Timestamp) -> pd.DatetimeIndex:
    future = pd.bdate_range(last_date + pd.Timedelta(days=1), periods=HORIZON_DAYS)
    return pd.DatetimeIndex([last_date]).append(future)


# ---------------------------------------------------------------------------
# 图表
# ---------------------------------------------------------------------------

def _style_figure(fig: go.Figure, height: int, show_legend: bool = True) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(l=8, r=10, t=42, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family='-apple-system, "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif',
            size=12,
            color="#334155",
        ),
        hovermode="x unified",
        hoverlabel=dict(bgcolor="#ffffff", bordercolor="#e2e8f0", font=dict(color="#0f172a", size=12)),
        legend=dict(
            orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
            font=dict(size=11, color="#475569"),
        ),
        showlegend=show_legend,
    )
    fig.update_xaxes(showgrid=False, showline=False, ticks="", tickfont=dict(color="#64748b"))
    fig.update_yaxes(gridcolor="#e2e8f0", zeroline=False, tickfont=dict(color="#64748b"))
    return fig


def _equity_figure(result, bench_ret_aligned: pd.Series) -> go.Figure:
    equity = result.equity / float(result.equity.iloc[0])
    bench_equity = (1.0 + bench_ret_aligned).cumprod()
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=equity.index, y=equity, mode="lines", name="策略净值",
            line=dict(color=BLUE, width=2.6),
            hovertemplate="策略 %{y:.3f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=bench_equity.index, y=bench_equity, mode="lines", name="沪深300",
            line=dict(color=SLATE, width=1.8, dash="dot"),
            hovertemplate="沪深300 %{y:.3f}<extra></extra>",
        )
    )
    fig.add_hline(y=1.0, line_color="#cbd5e1", line_width=1, line_dash="dot")
    fig.update_yaxes(title_text="净值（起点 = 1）", tickformat=".2f", title_font=dict(size=11))
    fig.update_xaxes(tickformat="%Y-%m")
    return _style_figure(fig, height=335)


def _drawdown_figure(result, bench_ret_aligned: pd.Series) -> go.Figure:
    equity = result.equity / float(result.equity.iloc[0])
    bench_equity = (1.0 + bench_ret_aligned).cumprod()
    dd = equity / equity.cummax() - 1.0
    bench_dd = bench_equity / bench_equity.cummax() - 1.0
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=dd.index, y=dd, mode="lines", name="策略回撤",
            line=dict(color=ROSE, width=1.8), fill="tozeroy",
            fillcolor="rgba(225, 29, 72, 0.11)",
            hovertemplate="策略回撤 %{y:.1%}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=bench_dd.index, y=bench_dd, mode="lines", name="基准回撤",
            line=dict(color=SLATE, width=1.4, dash="dot"),
            hovertemplate="基准回撤 %{y:.1%}<extra></extra>",
        )
    )
    fig.update_yaxes(title_text="回撤", tickformat=".0%", title_font=dict(size=11))
    fig.update_xaxes(tickformat="%Y-%m")
    return _style_figure(fig, height=335)


def _forecast_figure(forecast, dates: pd.DatetimeIndex) -> go.Figure:
    curve = forecast.curve
    fig = go.Figure()
    # 外带 P10–P90：先画下边界（隐藏），再用上边界填充
    fig.add_trace(
        go.Scatter(x=dates, y=curve["p10"], mode="lines", line=dict(width=0),
                   hoverinfo="skip", showlegend=False)
    )
    fig.add_trace(
        go.Scatter(
            x=dates, y=curve["p90"], mode="lines", name="P10–P90 区间",
            line=dict(width=0), fill="tonexty", fillcolor="rgba(37, 99, 235, 0.11)",
            hoverinfo="skip",
        )
    )
    # 内带 P25–P75
    fig.add_trace(
        go.Scatter(x=dates, y=curve["p25"], mode="lines", line=dict(width=0),
                   hoverinfo="skip", showlegend=False)
    )
    fig.add_trace(
        go.Scatter(
            x=dates, y=curve["p75"], mode="lines", name="P25–P75 区间",
            line=dict(width=0), fill="tonexty", fillcolor="rgba(37, 99, 235, 0.17)",
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates, y=curve["p50"], mode="lines", name="中位路径",
            line=dict(color=BLUE_DARK, width=2.8),
            hovertemplate="中位路径 %{y:.3f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates, y=curve["p10"], mode="lines", name="P10 / P90",
            line=dict(color="rgba(37, 99, 235, 0.55)", width=1.4, dash="dot"),
            hovertemplate="P10 %{y:.3f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates, y=curve["p90"], mode="lines", name="P10 / P90", showlegend=False,
            line=dict(color="rgba(37, 99, 235, 0.55)", width=1.4, dash="dot"),
            hovertemplate="P90 %{y:.3f}<extra></extra>",
        )
    )
    fig.add_hline(y=1.0, line_color="#94a3b8", line_width=1, line_dash="dot")
    fig.update_yaxes(title_text="相对初始净值（起点 = 1）", tickformat=".2f", title_font=dict(size=11))
    fig.update_xaxes(tickformat="%Y", nticks=7)
    return _style_figure(fig, height=400)


# ---------------------------------------------------------------------------
# 主页面
# ---------------------------------------------------------------------------

def main() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown(_HERO_HTML, unsafe_allow_html=True)

    try:
        panel = _load_panel()
        bench = _load_benchmark()
        names = _load_names()
    except Exception as exc:  # 数据文件缺失等
        st.error(f"数据加载失败：{exc}")
        st.caption("请确认 data/daily、data/benchmark 与 data/universe.csv 已随项目一起上传。")
        st.stop()

    data_start = panel.dates.min().date()
    data_end = panel.dates.max().date()
    codes = list(panel.codes)
    label_map = {
        code: (f"{names.get(code, '')}（{code}）" if names.get(code) else code)
        for code in codes
    }
    default_start = max(date(2020, 1, 1), data_start)
    if default_start >= data_end:
        default_start = data_start

    # ---------------------------- 侧边栏 ----------------------------
    with st.sidebar:
        st.markdown('<div class="side-title">⚙️ 参数面板</div>', unsafe_allow_html=True)
        st.caption("调整任何选项后，主页面会自动重新计算，无需点击运行按钮。")

        selected_codes = st.multiselect(
            "① 选择股票（可多选）",
            options=codes,
            default=codes,
            format_func=lambda c: label_map.get(c, c),
            key="selected_codes",
            placeholder="输入名称或代码搜索",
        )

        date_col1, date_col2 = st.columns(2, gap="small")
        with date_col1:
            start_date = st.date_input(
                "② 回测开始日期",
                min_value=data_start,
                max_value=data_end,
                value=default_start,
                key="start_date",
            )
        with date_col2:
            end_date = st.date_input(
                "③ 回测结束日期",
                min_value=data_start,
                max_value=data_end,
                value=data_end,
                key="end_date",
            )

        fast = st.slider(
            "④ 短均线窗口（交易日）", min_value=5, max_value=60, value=20, step=5,
            key="fast",
        )
        slow = st.slider(
            "⑤ 长均线窗口（交易日）", min_value=20, max_value=240, value=60, step=10,
            key="slow",
        )
        top_n = st.slider(
            "⑥ 目标持仓数", min_value=1, max_value=10, value=5, step=1, key="top_n",
            help="最多同时持有几只股票；若旧持仓因停牌/跌停卖不出，实际持仓可能暂时超过目标数。",
        )
        momentum = st.slider(
            "⑦ 动量排序窗口（交易日）", min_value=0, max_value=60, value=20, step=5,
            key="momentum",
            help="在均线条件满足的股票中按过去 N 日涨跌幅排序，取前 N 只。设为 0 表示不排序。",
        )
        rebalance_label = st.selectbox(
            "⑧ 调仓频率", options=["每周", "每月", "每日"], index=0, key="rebalance",
            help="调仓信号在期末最后一个交易日收盘产生，下一个交易日开盘执行。",
        )
        exclude_st = st.checkbox(
            "剔除 ST 股票", value=True, key="exclude_st",
            help="按信号日当天的 ST 标记过滤；停牌股票始终不会入选。",
        )

        st.divider()
        st.markdown(
            f'<div class="side-note">数据区间：{data_start:%Y-%m-%d} ~ {data_end:%Y-%m-%d}<br>'
            f"内置 {len(codes)} 只 A 股 · 日线后复权价格 · 基准沪深 300</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="side-warning">⚠️ 本页面是金融工程课程演示，所有结果不构成投资建议。</div>',
            unsafe_allow_html=True,
        )

    # ---------------------------- 输入校验 ----------------------------
    if not selected_codes:
        st.warning("请至少选择一只股票，然后调整参数。")
        st.stop()
    if start_date >= end_date:
        st.error("回测开始日期必须早于结束日期，请在左侧重新选择。")
        st.stop()
    if fast >= slow:
        st.error("短均线窗口必须小于长均线窗口，请在左侧重新选择参数。")
        st.stop()

    # ---------------------------- 运行回测和预测 ----------------------------
    forecast = None
    forecast_error: str | None = None
    try:
        with st.spinner("正在回测并模拟未来 5 年……"):
            targets = dual_ma_targets(
                panel.adj_close[selected_codes],
                fast_window=int(fast),
                slow_window=int(slow),
                top_n=min(int(top_n), len(selected_codes)),
                momentum_lookback=int(momentum),
                rebalance=REBALANCE_LABELS[rebalance_label],
                tradestatus=panel.tradestatus[selected_codes],
                is_st=panel.is_st[selected_codes],
                exclude_st=exclude_st,
            )
            result = run_backtest(
                panel, targets, BacktestConfig(),
                start=start_date.strftime("%Y-%m-%d"),
                end=end_date.strftime("%Y-%m-%d"),
            )
            metrics = compute_metrics(
                result.daily_return,
                result.equity,
                benchmark_returns=bench["ret"],
                turnover=result.turnover,
                costs=result.cost,
            )
            daily_returns = result.daily_return.iloc[1:].dropna()
            if len(daily_returns) >= MIN_FORECAST_OBS:
                forecast = monte_carlo_forecast(
                    daily_returns,
                    horizon_days=HORIZON_DAYS,
                    n_paths=FORECAST_PATHS,
                    seed=FORECAST_SEED,
                )
            else:
                forecast_error = (
                    f"回测区间内只有 {len(daily_returns)} 个有效日收益观测（少于 {MIN_FORECAST_OBS} 个），"
                    "暂不生成 5 年情景模拟。可以拉长回测区间后再看。"
                )
    except Exception as exc:
        st.error(f"回测计算失败：{exc}")
        st.stop()

    actual_start = result.index[0].strftime("%Y-%m-%d")
    actual_end = result.index[-1].strftime("%Y-%m-%d")
    bench_ret_aligned = _align_benchmark_returns(bench, result.index)

    chips = [
        ("回测区间", f"{actual_start} ~ {actual_end}"),
        ("股票数", f"{len(selected_codes)} / {len(codes)} 只"),
        ("策略", f"双均线 {fast}/{slow} + 动量 {momentum} 日"),
        ("调仓", rebalance_label),
        ("基准", BENCHMARK_NAME),
    ]
    st.markdown(
        '<div class="chip-row">'
        + "".join(
            f'<span class="chip"><b>{html.escape(k)}</b> {html.escape(v)}</span>'
            for k, v in chips
        )
        + "</div>",
        unsafe_allow_html=True,
    )
    for warning in result.warnings:
        st.warning(warning)

    # ---------------------------- 01 历史回测 ----------------------------
    st.markdown(
        '<div class="section-head"><span class="section-num">01</span><h2>历史回测结果</h2></div>'
        '<p class="section-sub">双均线趋势 + 动量筛选 + 等权组合。信号在 T 日收盘产生，T+1 日开盘成交；'
        "收益已扣除佣金、印花税、过户费与滑点。</p>",
        unsafe_allow_html=True,
    )

    _render_cards(
        [
            {
                "label": "累计收益",
                "value": _pct(metrics.get("total_return"), signed=True),
                "note": f"期末净值 {_num(metrics.get('final_equity'), 3)}x",
                "accent": "blue",
            },
            {
                "label": "年化收益",
                "value": _pct(metrics.get("annual_return"), signed=True),
                "note": f"{int(metrics.get('n_days', 0)):,} 个交易日 · 几何年化",
                "accent": "emerald",
            },
            {
                "label": "最大回撤",
                "value": _pct(metrics.get("max_drawdown")),
                "note": f"谷值日 {_date(metrics.get('max_drawdown_trough'))}",
                "accent": "rose",
            },
            {
                "label": "夏普比率",
                "value": _num(metrics.get("sharpe")),
                "note": "按日收益计算 · 无风险利率取 0",
                "accent": "violet",
            },
        ]
    )
    _render_cards(
        [
            {
                "label": "年化波动率",
                "value": _pct(metrics.get("annual_volatility")),
                "note": "日收益标准差 × √252",
                "accent": "slate",
            },
            {
                "label": "基准年化收益",
                "value": _pct(metrics.get("benchmark_annual_return"), signed=True),
                "note": BENCHMARK_NAME,
                "accent": "cyan",
            },
            {
                "label": "年化超额收益",
                "value": _pct(metrics.get("excess_annual_return"), signed=True),
                "note": "策略年化 − 基准年化",
                "accent": "amber",
            },
            {
                "label": "年化单边换手率",
                "value": _num(metrics.get("annual_turnover_oneway")) + "x",
                "note": f"年化交易成本 {_pct(metrics.get('annualized_trading_cost'))}",
                "accent": "blue",
            },
        ]
    )

    chart_col1, chart_col2 = st.columns([1.18, 0.82], gap="medium")
    with chart_col1:
        with st.container(border=True):
            st.markdown('<div class="chart-title">策略净值 vs 沪深300（起点 = 1）</div>', unsafe_allow_html=True)
            st.plotly_chart(
                _equity_figure(result, bench_ret_aligned),
                width="stretch", config=PLOTLY_CONFIG,
            )
    with chart_col2:
        with st.container(border=True):
            st.markdown('<div class="chart-title">回撤曲线</div>', unsafe_allow_html=True)
            st.plotly_chart(
                _drawdown_figure(result, bench_ret_aligned),
                width="stretch", config=PLOTLY_CONFIG,
            )

    with st.expander("查看完整指标、费用假设与最近调仓记录"):
        metric_rows = [
            ("累计收益", _pct(metrics.get("total_return"), signed=True)),
            ("年化收益", _pct(metrics.get("annual_return"), signed=True)),
            ("年化波动率", _pct(metrics.get("annual_volatility"))),
            ("夏普比率（无风险利率 = 0）", _num(metrics.get("sharpe"))),
            ("最大回撤", _pct(metrics.get("max_drawdown"))),
            ("最大回撤峰值日", _date(metrics.get("max_drawdown_peak"))),
            ("最大回撤谷值日", _date(metrics.get("max_drawdown_trough"))),
            ("最大回撤修复日", _date(metrics.get("max_drawdown_recovery"))),
            ("Calmar 比率", _num(metrics.get("calmar"))),
            ("日胜率", _pct(metrics.get("daily_win_rate"))),
            ("单日最大涨幅", _pct(metrics.get("best_day"), signed=True)),
            ("单日最大跌幅", _pct(metrics.get("worst_day"), signed=True)),
            ("期末净值", _num(metrics.get("final_equity"), 3) + "x"),
            ("年化单边换手率", _num(metrics.get("annual_turnover_oneway")) + "x"),
            ("累计交易成本（占净值比）", _pct(metrics.get("total_trading_cost"))),
            ("年化交易成本（占净值比）", _pct(metrics.get("annualized_trading_cost"))),
        ]
        if "benchmark_annual_return" in metrics:
            metric_rows += [
                ("基准累计收益", _pct(metrics.get("benchmark_total_return"), signed=True)),
                ("基准年化收益", _pct(metrics.get("benchmark_annual_return"), signed=True)),
                ("基准年化波动率", _pct(metrics.get("benchmark_annual_volatility"))),
                ("基准最大回撤", _pct(metrics.get("benchmark_max_drawdown"))),
                ("年化超额收益", _pct(metrics.get("excess_annual_return"), signed=True)),
                ("Beta", _num(metrics.get("beta"), 3)),
                ("年化 Alpha（未扣无风险利率）", _pct(metrics.get("annual_alpha"), signed=True)),
                ("跟踪误差", _pct(metrics.get("tracking_error"))),
                ("信息比率", _num(metrics.get("information_ratio"))),
            ]
        st.dataframe(
            pd.DataFrame(metric_rows, columns=["指标", "数值"]),
            hide_index=True, width="stretch",
        )
        st.caption(
            "费用假设：佣金 0.030%（双边，单笔最低 5 元）；印花税仅卖出，"
            "2023-08-28 前 0.10%、之后 0.05%；过户费双边，2022-04-29 前 0.002%、之后 0.001%；"
            "滑点 0.05%（双边，按成交额）。"
        )

        trades = result.trades.copy()
        if len(trades):
            st.markdown(f"**最近调仓记录**（共 {len(trades):,} 条实际成交，下面显示最近 15 条）")
            trades["date"] = pd.to_datetime(trades["date"]).dt.strftime("%Y-%m-%d")
            trades["side"] = trades["side"].map({"buy": "买入", "sell": "卖出"}).fillna(trades["side"])
            trades = trades.rename(
                columns={
                    "date": "日期", "code": "代码", "side": "方向",
                    "delta_weight": "权重变化", "value": "成交额（元）",
                }
            )
            trades["权重变化"] = trades["权重变化"].map(lambda v: f"{v:+.2%}")
            trades["成交额（元）"] = trades["成交额（元）"].map(lambda v: f"{v:,.0f}")
            st.dataframe(trades.tail(15).iloc[::-1], hide_index=True, width="stretch")
        else:
            st.info("回测区间内没有发生调仓。")

        daily_download = result.to_frame()
        daily_download.insert(0, "date", daily_download.index.strftime("%Y-%m-%d"))
        daily_download["benchmark_equity"] = (
            (1.0 + bench_ret_aligned).cumprod().to_numpy()
        )
        daily_download = daily_download.reset_index(drop=True)
        st.download_button(
            "⬇️ 下载每日回测数据（CSV）",
            data=daily_download.to_csv(index=False).encode("utf-8-sig"),
            file_name="a_share_backtest_daily.csv",
            mime="text/csv",
            key="download_equity_csv",
        )

    # ---------------------------- 02 未来 5 年模拟 ----------------------------
    st.markdown(
        '<div class="section-head"><span class="section-num">02</span><h2>未来 5 年收益模拟</h2></div>'
        '<p class="section-sub">把回测期的策略日收益当作经验分布，有放回地随机抽取 1,260 个交易日，'
        "重复 3,000 条路径。输出是<strong>假设性情景分布</strong>，不是对真实未来的预测。</p>",
        unsafe_allow_html=True,
    )

    if forecast is not None:
        s = forecast.summary
        _render_cards(
            [
                {
                    "label": "5 年累计收益 · 悲观（P10）",
                    "value": _pct(s["p10_cumulative_return"], signed=True),
                    "note": f"对应年化 {_pct(s['p10_annualized_return'], signed=True)}",
                    "accent": "amber",
                },
                {
                    "label": "5 年累计收益 · 中位（P50）",
                    "value": _pct(s["p50_cumulative_return"], signed=True),
                    "note": f"对应年化 {_pct(s['p50_annualized_return'], signed=True)}",
                    "accent": "blue",
                },
                {
                    "label": "5 年累计收益 · 乐观（P90）",
                    "value": _pct(s["p90_cumulative_return"], signed=True),
                    "note": f"对应年化 {_pct(s['p90_annualized_return'], signed=True)}",
                    "accent": "emerald",
                },
                {
                    "label": "5 年正收益概率（模拟）",
                    "value": _pct(s["probability_positive"]),
                    "note": f"{FORECAST_PATHS:,} 条路径中终值大于 1 的比例",
                    "accent": "violet",
                },
            ]
        )
        forecast_dates = _forecast_date_index(result.index[-1])
        with st.container(border=True):
            st.markdown(
                f'<div class="chart-title">未来 5 年净值路径分位带（{actual_end} → 未来 {HORIZON_DAYS:,} 个交易日）</div>',
                unsafe_allow_html=True,
            )
            st.plotly_chart(
                _forecast_figure(forecast, forecast_dates),
                width="stretch", config=PLOTLY_CONFIG,
            )
        st.markdown(
            '<div class="forecast-meta">'
            f'<b>P5 – P95 累计收益：</b>{_pct(s["p05_cumulative_return"], signed=True)} ~ '
            f'{_pct(s["p95_cumulative_return"], signed=True)}　·　'
            f'<b>年化中位：</b>{_pct(s["p50_annualized_return"], signed=True)}　·　'
            f'<b>样本：</b>{int(s["n_observations"]):,} 个日收益观测　·　'
            f'<b>随机种子：</b>{forecast.seed}　·　'
            f'<b>模拟路径：</b>{forecast.n_paths:,} 条'
            "</div>",
            unsafe_allow_html=True,
        )
        st.caption("横轴日期按工作日从回测最后一天向后推算，未剔除法定节假日；1,260 个交易日按 5 × 252 天假设。")
        with st.expander("查看 5 年收益分位数明细"):
            percentile_labels = [
                ("p05", "P5"), ("p10", "P10"), ("p25", "P25"), ("p50", "P50"),
                ("p75", "P75"), ("p90", "P90"), ("p95", "P95"),
            ]
            pct_rows = []
            for key, label in percentile_labels:
                cum = s[f"{key}_cumulative_return"]
                if key in ("p05", "p25", "p75", "p95"):
                    ann = (1.0 + cum) ** (1.0 / HORIZON_YEARS) - 1.0 if cum > -1 else -1.0
                else:
                    ann = s[f"{key}_annualized_return"]
                pct_rows.append(
                    (label, _pct(cum, signed=True), _pct(ann, signed=True))
                )
            st.dataframe(
                pd.DataFrame(pct_rows, columns=["分位", "5 年累计收益", "对应年化收益"]),
                hide_index=True, width="stretch",
            )
            st.caption(
                "P10 = 仅有 10% 的模拟路径比它更差；P90 = 有 90% 的模拟路径比它更差。"
                f" 模拟平均累计收益 {_pct(s['expected_cumulative_return'], signed=True)}，"
                f"5 年亏损超过 20% 的路径占比 {_pct(s['probability_loss_gt_20pct'])}。"
            )
    else:
        st.info(forecast_error or "当前回测区间太短，暂未生成未来 5 年模拟。")

    with st.expander("预测是怎么算的？有哪些局限？"):
        st.markdown(
            f"""
**计算步骤**

1. 取回测期策略的**每日净值收益率**（已扣除交易成本），共 {len(daily_returns):,} 个有效观测；
2. 假设未来每个交易日的收益都独立地来自这份历史日收益的“经验分布”——有放回地随机抽样；
3. 抽取 1,260 个交易日（5 × 252）组成一条未来路径，重复 3,000 次；
4. 对 5 年累计收益取分位数，并画出逐日 P10–P90、P25–P75 区间与中位路径。

**重要局限（写进课程报告可以加分）**

- 模拟只重排历史日收益，**假设未来与回测期同分布**；现实中市场制度、波动率、相关性都会变化；
- i.i.d. 抽样忽略了波动率聚集、动量/反转、尾部风险和宏观周期；
- 它预测的是**策略组合的收益情景**，不是某只股票未来的价格或真实收益；
- 回测股票池是当前大市值股票（存在幸存者偏差），历史越短、结果越不稳定；
- 所有数字仅供课程演示，**不构成任何投资建议**。
"""
        )

    # ---------------------------- 03 规则与局限 ----------------------------
    st.markdown(
        '<div class="section-head"><span class="section-num">03</span><h2>回测规则与数据说明</h2></div>'
        '<p class="section-sub">读懂结果之前，先知道数字是怎么来的。</p>',
        unsafe_allow_html=True,
    )
    rule_col1, rule_col2 = st.columns(2, gap="medium")
    with rule_col1:
        with st.container(border=True):
            st.markdown(
                """
**交易规则**
- **信号与成交**：T 日收盘生成目标权重，T+1 日开盘成交；只做多、无杠杆。
- **T+1**：每天只在开盘调仓一次，当日买入的股票最早下一交易日开盘才能卖出。
- **涨跌停**：开盘价封涨停不能买、封跌停不能卖；主板 10% / 主板 ST 5% / 创业板与科创板 20% / 北交所 30%（创业板 2020-08-24 前 10%）。
- **停牌**：`tradestatus != 1` 不能交易，估值保持前收。
- **成本**：佣金 0.030%（双边，最低 5 元）、滑点 0.05%（双边）、印花税（仅卖出）、过户费（双边）。
- **复权**：信号和收益用后复权价；涨跌停用未复权开盘价。
"""
            )
    with rule_col2:
        with st.container(border=True):
            st.markdown(
                f"""
**数据与已知简化**
- 数据来自 baostock 日线，内置 {len(codes)} 只大盘股与沪深 300 价格指数，区间 {data_start:%Y-%m-%d} ~ {data_end:%Y-%m-%d}。
- 股票池是**当前**大市值股票，有幸存者偏差；5 年历史 + 单一策略参数没有经过样本外检验。
- 未模拟：整手取整、新股无涨跌幅限制、盘口/成交量限制、退市整理期、分红到账与红利税。
- 基准是沪深 300 **价格指数**，不包含股息。
- 预测为蒙特卡洛情景模拟，不是真实预测；完整说明见仓库 README。
"""
            )

    st.markdown(
        """
<div class="disclaimer">
  <b>⚠️ 课程作业声明</b>　本应用为金融工程课程作业，仅用于学习与演示。页面中的回测、指标与“未来 5 年收益模拟”均为
  基于历史数据的假设性计算与情景推演，<b>不构成任何投资建议、收益承诺或个股推荐</b>。历史表现不代表未来，
  模拟结果可能严重偏离真实情况，请勿据此进行实际投资。
</div>
""",
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="footer">数据来源：baostock（后复权日线）· 基准：沪深 300 价格指数 · '
        f'数据截至 {data_end:%Y-%m-%d} · 生成时间 {datetime.now().strftime("%Y-%m-%d %H:%M")}</div>',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
