"""数据下载与存储（baostock + Parquet）。

设计要点
--------
- 每只股票一个 Parquet 文件（``data/daily/{code}.parquet``），方便增量更新，
  也可以直接用 DuckDB / pandas 做 SQL 查询。
- 同时保存**未复权**价格与**后复权**价格：
  * 未复权价格用于判断涨跌停、ST 等交易规则；
  * 后复权价格用于计算收益和均线，避免分红送转造成价格跳空。
- 字段统一为小写英文，``pct_chg`` 沿用 baostock 的百分数口径（例如 1.23 表示 +1.23%）。

数据源：https://www.baostock.com/ （免费，需联网）。本项目仅用于学习研究。
"""
from __future__ import annotations

import json
import re
import time
import warnings
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Iterator, Sequence

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: 可直接用于演示的股票池（当前市值较大、流动性较好的股票；存在幸存者偏差）
DEMO_CODES: dict[str, str] = {
    "sh.600519": "贵州茅台",
    "sh.600036": "招商银行",
    "sh.601318": "中国平安",
    "sh.600900": "长江电力",
    "sh.600276": "恒瑞医药",
    "sh.601888": "中国中免",
    "sh.688981": "中芯国际",
    "sh.688111": "金山办公",
    "sz.000001": "平安银行",
    "sz.000002": "万科A",
    "sz.000333": "美的集团",
    "sz.000858": "五粮液",
    "sz.002594": "比亚迪",
    "sz.002415": "海康威视",
    "sz.300750": "宁德时代",
    "sz.300059": "东方财富",
}

RAW_FIELDS = (
    "date,code,open,high,low,close,preclose,volume,amount,"
    "turn,tradestatus,pctChg,isST"
)
ADJ_FIELDS = "date,code,close"

DAILY_COLUMNS = [
    "date",
    "code",
    "open",
    "high",
    "low",
    "close",
    "preclose",
    "volume",
    "amount",
    "turn",
    "tradestatus",
    "pct_chg",
    "is_st",
    "adj_factor",
    "adj_open",
    "adj_high",
    "adj_low",
    "adj_close",
]

# ---------------------------------------------------------------------------
# 代码规范化
# ---------------------------------------------------------------------------

def normalize_code(code: str) -> str:
    """把常见写法统一成 baostock 的 ``sh.600519`` / ``sz.000001`` 形式。

    支持 ``600519``、``600519.SH``、``SH600519``、``sh.600519`` 等写法。
    """
    if code is None:
        raise ValueError("股票代码不能为空")
    s = str(code).strip().lower().replace("_", ".")
    m = re.fullmatch(r"(sh|sz|bj)[.\s]?(\d{6})", s)
    if m:
        return f"{m.group(1)}.{m.group(2)}"
    m = re.fullmatch(r"(\d{6})[.\s]?(sh|sz|bj)", s)
    if m:
        return f"{m.group(2)}.{m.group(1)}"
    m = re.fullmatch(r"(\d{6})", s)
    if not m:
        raise ValueError(f"无法识别的股票代码: {code!r}")
    num = m.group(1)
    if num[0] in "69":
        exchange = "sh"
    elif num[0] in "023":
        exchange = "sz"
    elif num[0] in "48":
        exchange = "bj"
    else:
        raise ValueError(f"无法根据代码前缀判断交易所: {code!r}")
    return f"{exchange}.{num}"


# ---------------------------------------------------------------------------
# baostock 会话与查询工具
# ---------------------------------------------------------------------------

def _import_bs():
    try:
        import baostock as bs  # type: ignore
    except ImportError as exc:  # pragma: no cover - 取决于运行环境
        raise ImportError(
            "缺少 baostock，请先执行 `pip install -r requirements.txt`。"
        ) from exc
    return bs


@contextmanager
def baostock_session() -> Iterator[object]:
    """登录 baostock，并在结束时自动登出。"""
    bs = _import_bs()
    lg = bs.login()
    if str(lg.error_code) != "0":
        raise RuntimeError(f"baostock 登录失败: {lg.error_code} {lg.error_msg}")
    try:
        yield bs
    finally:
        try:
            bs.logout()
        except Exception:  # pragma: no cover - 清理阶段不掩盖原始异常
            pass


def _result_to_frame(rs) -> pd.DataFrame:
    """把 baostock ResultData 转成 DataFrame（不修改列名）。"""
    if str(rs.error_code) != "0":
        raise RuntimeError(f"baostock 查询失败: {rs.error_code} {rs.error_msg}")
    rows: list[list[str]] = []
    while rs.next():
        rows.append(rs.get_row_data())
    return pd.DataFrame(rows, columns=list(rs.fields))


def _query_history(
    bs,
    code: str,
    fields: str,
    start: str,
    end: str,
    adjustflag: str,
) -> pd.DataFrame:
    rs = bs.query_history_k_data_plus(
        code,
        fields,
        start_date=start,
        end_date=end,
        frequency="d",
        adjustflag=adjustflag,
    )
    if str(rs.error_code) != "0":
        raise RuntimeError(
            f"查询 {code} 历史行情失败: {rs.error_code} {rs.error_msg}"
        )
    return _result_to_frame(rs)


# ---------------------------------------------------------------------------
# 单个标的的日线数据
# ---------------------------------------------------------------------------

def _clean_price_columns(df: pd.DataFrame) -> pd.DataFrame:
    for col in ("open", "high", "low", "close", "preclose"):
        if col in df.columns:
            values = pd.to_numeric(df[col], errors="coerce")
            # baostock 对停牌日有时返回 0/空串，这里统一视为缺失
            df[col] = values.mask(values <= 0)
    return df


def fetch_stock_daily(
    bs,
    code: str,
    start: str = "2019-01-01",
    end: str | None = None,
) -> pd.DataFrame:
    """下载一只股票的日线（未复权 + 后复权收盘价）并整理成标准长表。

    Parameters
    ----------
    bs : baostock module
    code : 形如 ``sh.600519`` 的代码
    start, end : ``YYYY-MM-DD``；``end=None`` 时由 baostock 返回至最新
    """
    code = normalize_code(code)
    if end is None:
        end = date.today().strftime("%Y-%m-%d")
    raw = _query_history(bs, code, RAW_FIELDS, start, end, adjustflag="3")
    if raw.empty:
        raise ValueError(f"{code} 在 {start} ~ {end} 没有行情数据")

    raw["date"] = pd.to_datetime(raw["date"], errors="coerce")
    raw["code"] = code
    for col in raw.columns:
        if col not in ("date", "code"):
            raw[col] = pd.to_numeric(raw[col], errors="coerce")
    raw = raw.rename(columns={"pctChg": "pct_chg", "isST": "is_st"})
    raw = _clean_price_columns(raw)
    raw["tradestatus"] = raw["tradestatus"].fillna(0).astype("int8")
    raw["is_st"] = raw["is_st"].fillna(0).astype("int8")
    raw = raw.dropna(subset=["date"]).drop_duplicates("date", keep="last")

    # 后复权收盘价（adjustflag='1' 为后复权）
    adj = _query_history(bs, code, ADJ_FIELDS, start, end, adjustflag="1")
    if adj.empty:
        warnings.warn(f"{code} 无后复权数据，退化为使用未复权收盘价。")
        raw["adj_close"] = raw["close"]
    else:
        adj["date"] = pd.to_datetime(adj["date"], errors="coerce")
        adj["adj_close"] = pd.to_numeric(adj["close"], errors="coerce")
        adj = adj.dropna(subset=["date"]).drop_duplicates("date", keep="last")
        df = raw.merge(adj[["date", "adj_close"]], on="date", how="left")
        missing = df["adj_close"].isna() & df["close"].notna()
        if missing.any():
            warnings.warn(
                f"{code} 有 {int(missing.sum())} 行缺少后复权数据，暂用未复权收盘价补足。"
            )
            df.loc[missing, "adj_close"] = df.loc[missing, "close"]
        raw = df

    # 用复权因子把 OHLC 全部换算到后复权口径。
    # 对停牌日（close 缺失）的因子向前填充，保证估值不跳变；
    # 后复权收盘价优先保留 baostock 给出的调整值（即使当日未复权 close 缺失）。
    adj_close_series = raw["adj_close"].copy()
    factor = adj_close_series / raw["close"]
    raw["adj_factor"] = factor.ffill().bfill()
    for col in ("open", "high", "low"):
        raw[f"adj_{col}"] = raw[col] * raw["adj_factor"]
    raw["adj_close"] = adj_close_series.fillna(raw["close"] * raw["adj_factor"])
    raw = raw.sort_values("date").reset_index(drop=True)

    # 保证列齐全（某些老数据可能没有 turn 等字段）
    for col in DAILY_COLUMNS:
        if col not in raw.columns:
            raw[col] = np.nan
    return raw[DAILY_COLUMNS]


def fetch_index_daily(
    bs,
    code: str,
    start: str = "2019-01-01",
    end: str | None = None,
) -> pd.DataFrame:
    """下载指数日线（用于基准比较），保存 date / close / pct_chg。"""
    code = normalize_code(code)
    if end is None:
        end = date.today().strftime("%Y-%m-%d")
    last_exc: Exception | None = None
    for fields in ("date,code,close,pctChg", "date,code,close"):
        try:
            df = _query_history(bs, code, fields, start, end, adjustflag="3")
        except Exception as exc:  # 字段不被支持时尝试简化字段
            last_exc = exc
            continue
        if df.empty:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df["code"] = code
        df["close"] = pd.to_numeric(df["close"], errors="coerce")
        if "pctChg" in df.columns:
            df["pct_chg"] = pd.to_numeric(df["pctChg"], errors="coerce")
        else:
            df["pct_chg"] = df["close"].pct_change() * 100.0
        df = df.dropna(subset=["date"]).drop_duplicates("date", keep="last")
        return df[["date", "code", "close", "pct_chg"]].sort_values("date").reset_index(drop=True)
    raise RuntimeError(f"指数 {code} 下载失败: {last_exc}")


# ---------------------------------------------------------------------------
# 股票池
# ---------------------------------------------------------------------------

def _filter_stock_codes(df: pd.DataFrame) -> pd.DataFrame:
    if "code" not in df.columns:
        return df
    pattern = r"^(sh\.(60|68)|sz\.(00|30)|bj\.)"
    return df[df["code"].astype(str).str.match(pattern)].copy()


def resolve_universe(
    bs,
    kind: str = "demo",
    codes: Sequence[str] | str | None = None,
    limit: int | None = None,
    as_of: str | None = None,
) -> pd.DataFrame:
    """解析股票池，返回包含 code / name 两列的 DataFrame。

    kind:
      * ``demo``  : 内置 16 只演示股票
      * ``custom``: 由 ``codes`` 指定（逗号分隔字符串或列表）
      * ``hs300`` : 沪深 300 **当前**成分股（baostock 不提供历史成分，存在幸存者偏差）
      * ``zz500`` : 中证 500 **当前**成分股
      * ``all``   : 指定日期（默认今天）的全部 A 股列表，数据量大，谨慎使用
    """
    kind = kind.lower()
    if kind == "demo":
        rows = [{"code": c, "name": n} for c, n in DEMO_CODES.items()]
        df = pd.DataFrame(rows)
    elif kind == "custom":
        if not codes:
            raise ValueError("使用 custom 股票池时必须通过 --codes 提供代码")
        if isinstance(codes, str):
            code_list = [c for c in codes.split(",") if c.strip()]
        else:
            code_list = list(codes)
        rows = []
        for c in code_list:
            normalized = normalize_code(c)
            rows.append({"code": normalized, "name": DEMO_CODES.get(normalized, "")})
        df = pd.DataFrame(rows)
    elif kind in ("hs300", "zz500"):
        rs = bs.query_hs300_stocks() if kind == "hs300" else bs.query_zz500_stocks()
        df = _result_to_frame(rs)
        if "code" not in df.columns:
            raise RuntimeError(f"获取 {kind} 成分股失败，返回列为 {list(df.columns)}")
        df = df.rename(columns={"code_name": "name"})
        if "name" not in df.columns:
            df["name"] = ""
        df["code"] = df["code"].map(normalize_code)
        df = df[["code", "name"]]
    elif kind == "all":
        day = as_of or date.today().strftime("%Y-%m-%d")
        rs = bs.query_all_stock(day=day)
        df = _result_to_frame(rs)
        if "code" not in df.columns:
            raise RuntimeError(f"获取全部股票列表失败，返回列为 {list(df.columns)}")
        df = df.rename(columns={"code_name": "name"})
        if "name" not in df.columns:
            df["name"] = ""
        df["code"] = df["code"].map(normalize_code)
        df = _filter_stock_codes(df)
    else:
        raise ValueError(f"未知的股票池类型: {kind}")

    df = (
        df.drop_duplicates("code")
        .sort_values("code")
        .reset_index(drop=True)
    )
    if limit is not None and limit > 0:
        df = df.head(int(limit)).reset_index(drop=True)
    return df[["code", "name"]]


# ---------------------------------------------------------------------------
# 批量下载
# ---------------------------------------------------------------------------

def download_universe(
    bs,
    universe: pd.DataFrame,
    start: str,
    end: str | None,
    out_dir: str | Path,
    *,
    skip_existing: bool = False,
    sleep_seconds: float = 0.1,
    verbose: bool = True,
) -> dict:
    """逐只下载并保存为 Parquet。返回包含成功/失败信息的 manifest。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if end is None:
        end = date.today().strftime("%Y-%m-%d")

    manifest: dict = {
        "source": "baostock",
        "downloaded_at": datetime.now().isoformat(timespec="seconds"),
        "start": start,
        "end": end,
        "price_adjustment": "未复权 + 后复权收盘",
        "stocks": [],
        "errors": [],
    }
    total = len(universe)
    for i, row in enumerate(universe.itertuples(index=False), start=1):
        code = normalize_code(row.code)
        path = out_dir / f"{code}.parquet"
        name = getattr(row, "name", "") or ""
        if skip_existing and path.exists():
            if verbose:
                print(f"[{i}/{total}] 跳过已存在 {code} {name}", flush=True)
            manifest["stocks"].append({"code": code, "name": name, "rows": None, "skipped": True})
            continue
        try:
            df = fetch_stock_daily(bs, code, start, end)
            tmp = path.with_suffix(".parquet.tmp")
            df.to_parquet(tmp, index=False)
            tmp.replace(path)
            manifest["stocks"].append({"code": code, "name": name, "rows": len(df)})
            if verbose:
                print(
                    f"[{i}/{total}] {code} {name}  {len(df)} 行  "
                    f"{df['date'].min().date()} ~ {df['date'].max().date()}",
                    flush=True,
                )
        except Exception as exc:
            manifest["errors"].append({"code": code, "error": str(exc)})
            if verbose:
                print(f"[{i}/{total}] 失败 {code} {name}: {exc}", flush=True)
        if sleep_seconds:
            time.sleep(sleep_seconds)

    # 记录股票池 CSV 与 manifest，方便复现
    universe.to_csv(out_dir.parent / "universe.csv", index=False, encoding="utf-8-sig")
    (out_dir.parent / "download_meta.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def save_benchmark(
    bs,
    code: str,
    start: str,
    end: str | None,
    out_dir: str | Path,
) -> pd.DataFrame:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    df = fetch_index_daily(bs, code, start, end)
    code = normalize_code(code)
    out_path = out_dir / f"{code}.parquet"
    df.to_parquet(out_path, index=False)
    return df


# ---------------------------------------------------------------------------
# 本地读取
# ---------------------------------------------------------------------------

def load_daily(
    data_dir: str | Path,
    codes: Sequence[str] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> pd.DataFrame:
    """读取 ``data_dir`` 下的所有 Parquet 并拼成长表。"""
    data_dir = Path(data_dir)
    files = sorted(data_dir.glob("*.parquet"))
    if codes is not None:
        wanted = {normalize_code(c) for c in codes}
        files = [f for f in files if f.stem in wanted]
    if not files:
        raise FileNotFoundError(
            f"{data_dir} 下没有 Parquet 数据。请先运行 scripts/download_baostock.py "
            "或 scripts/make_synthetic_data.py。"
        )
    frames = []
    for f in files:
        frame = pd.read_parquet(f)
        if "code" not in frame.columns:
            frame["code"] = f.stem
        frames.append(frame)
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"])
    for col in ("open", "high", "low", "close", "preclose", "adj_open", "adj_close",
                "adj_high", "adj_low", "adj_factor"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ("tradestatus", "is_st"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype("int8")
    if start is not None:
        df = df[df["date"] >= pd.Timestamp(start)]
    if end is not None:
        df = df[df["date"] <= pd.Timestamp(end)]
    return df.sort_values(["date", "code"]).reset_index(drop=True)


def load_benchmark(path: str | Path) -> pd.DataFrame:
    """读取基准指数文件，返回以 date 为索引、包含 close / ret 两列的数据。"""
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"])
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["date", "close"]).drop_duplicates("date", keep="last")
    df = df.sort_values("date").set_index("date")
    df["ret"] = df["close"].pct_change()
    return df[["close", "ret"]]


__all__ = [
    "DEMO_CODES",
    "DAILY_COLUMNS",
    "normalize_code",
    "baostock_session",
    "fetch_stock_daily",
    "fetch_index_daily",
    "resolve_universe",
    "download_universe",
    "save_benchmark",
    "load_daily",
    "load_benchmark",
]
