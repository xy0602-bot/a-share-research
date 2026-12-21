"""回测报告输出：CSV、JSON 与一个自包含的 HTML 报告（含内联 SVG 图表）。"""
from __future__ import annotations

import html
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .backtest import BacktestResult

_COLORS = ["#2563eb", "#94a3b8"]


# ---------------------------------------------------------------------------
# 格式化工具
# ---------------------------------------------------------------------------

def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, (float, np.floating)):
        return not math.isfinite(float(value))
    try:
        return bool(pd.isna(value))
    except Exception:
        return False


def _fmt_pct(value: Any, digits: int = 2) -> str:
    if _is_missing(value):
        return "—"
    return f"{float(value) * 100:.{digits}f}%"


def _fmt_num(value: Any, digits: int = 2) -> str:
    if _is_missing(value):
        return "—"
    return f"{float(value):.{digits}f}"


def _fmt_x(value: Any, digits: int = 2) -> str:
    if _is_missing(value):
        return "—"
    return f"{float(value):.{digits}f}x"


def _fmt_date(value: Any) -> str:
    if _is_missing(value):
        return "—"
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def _jsonable(value: Any) -> Any:
    """转成 JSON 可序列化对象：NaN -> null，Timestamp -> 字符串。"""
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        f = float(value)
        return None if not math.isfinite(f) else f
    if _is_missing(value):
        return None
    return value


# ---------------------------------------------------------------------------
# 内联 SVG 折线图
# ---------------------------------------------------------------------------

def _line_chart_svg(
    data: pd.DataFrame,
    colors: list[str],
    *,
    pct: bool = False,
    drawdown: bool = False,
    width: int = 980,
    height: int = 330,
) -> str:
    """生成简单折线图 SVG。``data`` 的 index 为日期，各列已对齐且尽量无缺失。"""
    if data.empty:
        return ""
    data = data.astype(float).ffill().bfill()
    values = data.to_numpy(dtype=float)
    lo, hi = float(np.nanmin(values)), float(np.nanmax(values))
    if drawdown:
        lo = min(lo, 0.0) * 1.08 if lo < 0 else -0.01
        hi = 0.0
    else:
        span = hi - lo
        if span <= 1e-12:
            span = max(abs(hi), 1.0) * 0.1
        lo -= span * 0.07
        hi += span * 0.07

    left, right, top, bottom = 66, 18, 14, 34
    plot_w = width - left - right
    plot_h = height - top - bottom
    n = len(data)
    xs = np.full(n, left + plot_w / 2.0)
    if n > 1:
        xs = left + np.arange(n) / (n - 1) * plot_w

    def y_of(v: float) -> float:
        return top + (hi - v) / (hi - lo) * plot_h

    def fmt_y(v: float) -> str:
        if pct:
            return f"{v * 100:.1f}%"
        return f"{v:.2f}"

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" height="auto" role="img" aria-label="回测曲线">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>',
    ]

    # 横向网格与 y 轴刻度
    for tick in np.linspace(lo, hi, 5):
        y = y_of(float(tick))
        parts.append(
            f'<line x1="{left}" y1="{y:.2f}" x2="{left + plot_w}" y2="{y:.2f}" '
            'stroke="#e2e8f0" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 8}" y="{y + 4:.2f}" text-anchor="end" '
            f'font-size="11" fill="#64748b">{html.escape(fmt_y(float(tick)))}</text>'
        )

    # x 轴刻度
    n_ticks = min(6, n)
    if n_ticks > 0:
        tick_idx = np.unique(np.linspace(0, n - 1, n_ticks).round().astype(int))
        short_period = n < 160
        for i in tick_idx:
            dt = pd.Timestamp(data.index[i])
            label = dt.strftime("%Y-%m-%d" if short_period else "%Y-%m")
            x = xs[i]
            parts.append(
                f'<line x1="{x:.2f}" y1="{top}" x2="{x:.2f}" y2="{top + plot_h}" '
                'stroke="#f1f5f9" stroke-width="1"/>'
            )
            parts.append(
                f'<text x="{x:.2f}" y="{height - 10}" text-anchor="middle" '
                f'font-size="11" fill="#64748b">{label}</text>'
            )

    # 零轴
    if lo < 0 < hi:
        y0 = y_of(0.0)
        parts.append(
            f'<line x1="{left}" y1="{y0:.2f}" x2="{left + plot_w}" y2="{y0:.2f}" '
            'stroke="#cbd5e1" stroke-width="1" stroke-dasharray="4 3"/>'
        )

    # 折线
    for j, col in enumerate(data.columns):
        vals = data[col].to_numpy(dtype=float)
        pts = " ".join(
            f"{xs[i]:.2f},{y_of(float(vals[i])):.2f}" for i in range(n)
        )
        color = colors[j % len(colors)]
        parts.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-linejoin="round" stroke-linecap="round" points="{pts}"/>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# HTML 报告
# ---------------------------------------------------------------------------

_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  margin: 0; padding: 32px 20px 60px; background: #f1f5f9; color: #0f172a;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  line-height: 1.6;
}
.wrap { max-width: 1080px; margin: 0 auto; }
h1 { font-size: 28px; margin: 0 0 6px; letter-spacing: -0.02em; }
h2 { font-size: 17px; margin: 0 0 14px; }
h3 { font-size: 14px; margin: 22px 0 8px; color: #334155; font-weight: 600; }
.sub { color: #64748b; font-size: 13px; margin-bottom: 22px; }
.card {
  background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px;
  padding: 22px 24px; margin-bottom: 18px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.cards {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px; margin-bottom: 18px;
}
.metric {
  background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px;
  padding: 14px 16px;
}
.metric .label { color: #64748b; font-size: 12px; }
.metric .value { font-size: 22px; font-weight: 700; margin-top: 2px; letter-spacing: -0.02em; }
.metric .value.neg { color: #dc2626; }
.metric .value.pos { color: #16a34a; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 8px 10px; border-bottom: 1px solid #f1f5f9; text-align: left; }
th { color: #64748b; font-weight: 500; background: #f8fafc; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tr:last-child td { border-bottom: none; }
.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
.legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 12px; color: #475569; margin-bottom: 4px; }
.legend span.sw { display: inline-block; width: 18px; height: 3px; border-radius: 2px; vertical-align: middle; margin-right: 6px; }
.muted { color: #64748b; font-size: 12px; }
.warn { background: #fff7ed; border: 1px solid #fed7aa; color: #9a3412; border-radius: 10px; padding: 12px 16px; font-size: 13px; margin-bottom: 14px; }
ul { margin: 6px 0 0 18px; padding: 0; }
li { margin: 4px 0; }
.footer { color: #94a3b8; font-size: 12px; text-align: center; margin-top: 28px; }
code { background: #f1f5f9; padding: 1px 5px; border-radius: 4px; font-size: 12px; }
@media (max-width: 720px) {
  .two-col { grid-template-columns: 1fr; }
  body { padding: 18px 10px 40px; }
  .card { padding: 16px; }
}
"""


def _metric_rows(metrics: Mapping[str, Any]) -> list[tuple[str, str]]:
    """返回详细指标表的 (名称, 已格式化数值) 列表。"""
    rows: list[tuple[str, str]] = [
        ("累计收益", _fmt_pct(metrics.get("total_return"))),
        ("年化收益", _fmt_pct(metrics.get("annual_return"))),
        ("年化波动率", _fmt_pct(metrics.get("annual_volatility"))),
        ("夏普比率", _fmt_num(metrics.get("sharpe"))),
        ("最大回撤", _fmt_pct(metrics.get("max_drawdown"))),
        ("最大回撤峰值日", _fmt_date(metrics.get("max_drawdown_peak"))),
        ("最大回撤谷值日", _fmt_date(metrics.get("max_drawdown_trough"))),
        ("最大回撤修复日", _fmt_date(metrics.get("max_drawdown_recovery"))),
        ("Calmar 比率", _fmt_num(metrics.get("calmar"))),
        ("日胜率", _fmt_pct(metrics.get("daily_win_rate"))),
        ("单日最大涨幅", _fmt_pct(metrics.get("best_day"))),
        ("单日最大跌幅", _fmt_pct(metrics.get("worst_day"))),
        ("期末净值", _fmt_x(metrics.get("final_equity"))),
        ("累计双边换手", _fmt_num(metrics.get("total_turnover_twosided"))),
        ("年化单边换手率", _fmt_x(metrics.get("annual_turnover_oneway"))),
        ("累计交易成本（占净值比）", _fmt_pct(metrics.get("total_trading_cost"))),
        ("年化交易成本（占净值比）", _fmt_pct(metrics.get("annualized_trading_cost"))),
    ]
    if "benchmark_annual_return" in metrics:
        rows.extend(
            [
                ("基准累计收益", _fmt_pct(metrics.get("benchmark_total_return"))),
                ("基准年化收益", _fmt_pct(metrics.get("benchmark_annual_return"))),
                ("基准年化波动率", _fmt_pct(metrics.get("benchmark_annual_volatility"))),
                ("基准夏普比率", _fmt_num(metrics.get("benchmark_sharpe"))),
                ("基准最大回撤", _fmt_pct(metrics.get("benchmark_max_drawdown"))),
                ("年化超额收益", _fmt_pct(metrics.get("excess_annual_return"))),
                ("Beta", _fmt_num(metrics.get("beta"), 3)),
                ("年化 Alpha（未扣无风险利率）", _fmt_pct(metrics.get("annual_alpha"))),
                ("跟踪误差", _fmt_pct(metrics.get("tracking_error"))),
                ("信息比率", _fmt_num(metrics.get("information_ratio"))),
            ]
        )
    return rows


def _table_html(rows: list[tuple[str, Any]], *, numeric: bool = True) -> str:
    body = []
    for label, value in rows:
        cls = ' class="num"' if numeric else ""
        body.append(f"<tr><td>{html.escape(str(label))}</td><td{cls}>{html.escape(str(value))}</td></tr>")
    return (
        '<table><thead><tr><th>指标</th><th class="num">数值</th></tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def _card_html(label: str, value: str, value_cls: str = "") -> str:
    return (
        '<div class="metric">'
        f'<div class="label">{html.escape(label)}</div>'
        f'<div class="value {value_cls}">{html.escape(value)}</div>'
        "</div>"
    )


def _value_class(value: Any) -> str:
    if _is_missing(value):
        return ""
    return "pos" if float(value) >= 0 else "neg"


def write_report(
    out_dir: str | Path,
    result: BacktestResult,
    metrics: Mapping[str, Any],
    *,
    strategy_name: str = "策略",
    strategy_params: Mapping[str, Any] | None = None,
    benchmark_name: str | None = None,
    benchmark_returns: pd.Series | None = None,
    universe_name: str = "",
    data_note: str = "",
    title: str | None = None,
) -> Path:
    """输出回测报告，返回 HTML 报告路径。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    config = result.config
    strategy_params = dict(strategy_params or {})

    # ---- 基准对齐 ----
    bench_ret: pd.Series | None = None
    bench_equity: pd.Series | None = None
    if benchmark_returns is not None:
        b = pd.Series(benchmark_returns).astype(float)
        if not isinstance(b.index, pd.DatetimeIndex):
            b.index = pd.to_datetime(b.index)
        b = b.reindex(result.index)
        if b.notna().sum() > 1:
            b.iloc[0] = 0.0  # 报告起点：策略与基准都从 1.0 开始
            bench_ret = b.fillna(0.0)
            bench_equity = (1.0 + bench_ret).cumprod()

    # ---- CSV / JSON ----
    frame = result.to_frame()
    if bench_equity is not None:
        frame["benchmark_equity"] = bench_equity
        frame["benchmark_return"] = bench_ret
    frame.index.name = "date"
    frame.to_csv(out_dir / "equity.csv", encoding="utf-8-sig")
    result.trades.to_csv(out_dir / "trades.csv", index=False, encoding="utf-8-sig")
    result.positions.to_csv(out_dir / "positions.csv", index_label="date", encoding="utf-8-sig")

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "strategy": {
            "name": strategy_name,
            "params": strategy_params,
        },
        "universe": {
            "name": universe_name,
            "n_stocks": len(result.positions.columns),
        },
        "benchmark": benchmark_name,
        "metrics": dict(metrics),
        "cost_assumptions": {
            "initial_cash": config.initial_cash,
            "commission_rate": config.commission_rate,
            "min_commission": config.min_commission,
            "stamp_duty_before_20230828": config.stamp_duty_rate_before_20230828,
            "stamp_duty_after_20230828": config.stamp_duty_rate_after_20230828,
            "transfer_fee_before_20220429": config.transfer_fee_rate_before_20220429,
            "transfer_fee_after_20220429": config.transfer_fee_rate_after_20220429,
            "slippage_rate": config.slippage_rate,
            "max_weight": config.max_weight,
        },
        "warnings": list(result.warnings),
        "data_note": data_note,
    }
    (out_dir / "metrics.json").write_text(
        json.dumps(_jsonable(payload), ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    # ---- 图表数据 ----
    strat_curve = result.equity / float(result.equity.iloc[0])
    chart_cols = {"策略": strat_curve}
    if bench_equity is not None:
        chart_cols["基准"] = bench_equity
    equity_chart = pd.DataFrame(chart_cols, index=result.index)
    equity_svg = _line_chart_svg(equity_chart, _COLORS[: len(chart_cols)])

    drawdowns = {"策略": strat_curve / strat_curve.cummax() - 1.0}
    if bench_equity is not None:
        drawdowns["基准"] = bench_equity / bench_equity.cummax() - 1.0
    dd_chart = pd.DataFrame(drawdowns, index=result.index)
    drawdown_svg = _line_chart_svg(dd_chart, ["#dc2626", "#94a3b8"][: len(drawdowns)], pct=True, drawdown=True)

    # ---- 参数与成本表 ----
    params_rows = [(k, v) for k, v in strategy_params.items()] if strategy_params else [("（无）", "")]
    params_html = _table_html([(str(k), str(v)) for k, v in params_rows], numeric=False)

    cost_rows = [
        ("初始资金（仅用于最低佣金/成交额换算）", f"{config.initial_cash:,.0f} 元"),
        ("佣金率（双边）", f"{config.commission_rate:.4%}，单笔最低 {config.min_commission:g} 元"),
        (
            "印花税（仅卖出）",
            f"{config.stamp_duty_rate_before_20230828:.3%}（2023-08-28 前）/ "
            f"{config.stamp_duty_rate_after_20230828:.3%}（之后）",
        ),
        (
            "过户费（双边）",
            f"{config.transfer_fee_rate_before_20220429:.4%}（2022-04-29 前）/ "
            f"{config.transfer_fee_rate_after_20220429:.4%}（之后）",
        ),
        ("滑点/冲击成本（双边，按成交额）", f"{config.slippage_rate:.3%}"),
        ("单票权重上限", f"{config.max_weight:.0%}"),
    ]
    cost_html = _table_html(cost_rows, numeric=False)

    # ---- 指标表与卡片 ----
    metric_table = _table_html(_metric_rows(metrics))
    cards = [
        ("累计收益", _fmt_pct(metrics.get("total_return")), _value_class(metrics.get("total_return"))),
        ("年化收益", _fmt_pct(metrics.get("annual_return")), _value_class(metrics.get("annual_return"))),
        ("最大回撤", _fmt_pct(metrics.get("max_drawdown")), "neg" if not _is_missing(metrics.get("max_drawdown")) else ""),
        ("夏普比率", _fmt_num(metrics.get("sharpe")), _value_class(metrics.get("sharpe"))),
        ("Calmar 比率", _fmt_num(metrics.get("calmar")), _value_class(metrics.get("calmar"))),
        ("年化单边换手率", _fmt_x(metrics.get("annual_turnover_oneway")), ""),
        ("年化交易成本", _fmt_pct(metrics.get("annualized_trading_cost")), "neg"),
    ]
    cards_html = "".join(_card_html(label, value, cls) for label, value, cls in cards)

    trade_days = int(result.trades["date"].nunique()) if len(result.trades) else 0
    trade_count = int(len(result.trades))
    warnings_html = ""
    if result.warnings:
        items = "".join(f"<li>{html.escape(str(w))}</li>" for w in result.warnings)
        warnings_html = f'<div class="warn"><strong>运行提示</strong><ul>{items}</ul></div>'

    legend = ["策略"]
    if bench_equity is not None:
        legend.append("基准")
    legend_html = "".join(
        f'<span><span class="sw" style="background:{_COLORS[i % len(_COLORS)]}"></span>'
        f"{html.escape(name)}</span>"
        for i, name in enumerate(legend)
    )
    dd_legend_html = "".join(
        f'<span><span class="sw" style="background:{color}"></span>{name}</span>'
        for name, color in zip(["策略", "基准"][: len(drawdowns)], ["#dc2626", "#94a3b8"])
    )

    start = _fmt_date(metrics.get("start"))
    end = _fmt_date(metrics.get("end"))
    n_days = metrics.get("n_days", "—")
    report_title = title or f"A 股量化回测报告 · {strategy_name}"
    data_note_html = f'<p class="muted">{html.escape(data_note)}</p>' if data_note else ""
    benchmark_line = html.escape(benchmark_name) if benchmark_name else "无"
    universe_line = html.escape(universe_name or "未指定")

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(report_title)}</title>
<style>{_CSS}</style>
</head>
<body>
<div class="wrap">
  <h1>{html.escape(report_title)}</h1>
  <div class="sub">
    区间 {start} ~ {end}（{n_days} 个交易日） · 股票池：{universe_line}（{len(result.positions.columns)} 只）
    · 基准：{benchmark_line}
  </div>
  {data_note_html}
  {warnings_html}

  <div class="cards">{cards_html}</div>

  <div class="card">
    <h2>净值与回撤</h2>
    <div class="legend">{legend_html}</div>
    {equity_svg}
    <h3>回撤曲线</h3>
    <div class="legend">{dd_legend_html}</div>
    {drawdown_svg}
    <p class="muted">策略与基准均以回测起点 = 1.0 归一化。回撤 = 净值 / 历史最高净值 - 1。</p>
  </div>

  <div class="card">
    <h2>绩效指标</h2>
    {metric_table}
    <p class="muted">
      年化收益按 252 个交易日几何年化；夏普比率按日收益计算、默认无风险利率为 0；
      波动率、跟踪误差为年化值；“累计交易成本”为每日成本率（占当日开盘净值比）的简单累加。
    </p>
  </div>

  <div class="two-col">
    <div class="card">
      <h2>策略参数</h2>
      {params_html}
    </div>
    <div class="card">
      <h2>交易与成本假设</h2>
      {cost_html}
    </div>
  </div>

  <div class="card">
    <h2>交易概况</h2>
    <table>
      <tbody>
        <tr><td>调仓/交易发生的交易日数</td><td class="num">{trade_days}</td></tr>
        <tr><td>成交笔数（按股票汇总）</td><td class="num">{trade_count}</td></tr>
        <tr><td>期间总交易成本</td><td class="num">{_fmt_pct(metrics.get("total_trading_cost"))}</td></tr>
        <tr><td>年化单边换手率</td><td class="num">{_fmt_x(metrics.get("annual_turnover_oneway"))}</td></tr>
      </tbody>
    </table>
    <p class="muted">逐笔调仓明细见同目录下的 <code>trades.csv</code>，每日净值与持仓见 <code>equity.csv</code> / <code>positions.csv</code>。</p>
  </div>

  <div class="card">
    <h2>规则与已知简化</h2>
    <ul>
      <li>信号在 T 日收盘产生，T+1 日开盘成交；只做多、无杠杆。</li>
      <li>停牌不能交易；开盘价触及涨停不能买入、触及跌停不能卖出（保守近似，未模拟盘中打开涨跌停）。</li>
      <li>涨跌停幅度：主板 10%，主板 ST 5%，创业板/科创板 20%，北交所 30%；创业板 2020-08-24 前为 10%。</li>
      <li>未模拟：整手取整、新股上市前几日无涨跌幅限制、盘口/成交量限制、分红到账时点、退市整理期等。</li>
      <li>使用后复权价格计算信号与收益，相当于假定分红送转再投资；基准为价格指数，未包含股息。</li>
      <li>股票池若使用当前指数成分或当前市值较大的股票，存在幸存者偏差。</li>
    </ul>
  </div>

  <div class="footer">
    由 a-share-research 学习项目生成 · {datetime.now().strftime("%Y-%m-%d %H:%M:%S")} · 仅供学习研究，不构成投资建议
  </div>
</div>
</body>
</html>
"""
    report_path = out_dir / "report.html"
    report_path.write_text(html_doc, encoding="utf-8")
    return report_path


__all__ = ["write_report"]
