# A 股量化回测学习项目

一个面向 **A 股市场、以学习为目的** 的日频回测研究小平台。目标不是直接实盘或者追求复杂策略，而是把"数据 → 信号 → 交易规则 → 回测 → 绩效 → 报告"的完整链路自己动手跑通。

主要功能：

- 从 baostock 下载 A 股日线（未复权价格 + 后复权收盘价），保存为 Parquet；
- 提供离线合成数据生成器，没有网络也能跑通全部流程；
- 自研向量化日频回测引擎，模拟 A 股主要规则：
  - T+1；
  - 停牌不能交易；
  - 开盘涨停不能买、开盘跌停不能卖；
  - 主板 / ST / 创业板 / 科创板 / 北交所的涨跌幅限制；
  - 佣金（含最低 5 元）、印花税、过户费、滑点；
- 示例策略：双均线趋势 + 动量筛选 + 等权组合；
- **Streamlit 单页 Web 应用 `app.py`**：任何人打开链接即可选择 A 股股票、调整策略参数、查看历史回测，并得到**未来 5 年收益的蒙特卡洛情景模拟**（3,000 条路径 × 1,260 个交易日）；
- 绩效指标（年化收益、波动、夏普、最大回撤、换手、成本、基准对比等）；
- 自动生成包含净值曲线、回撤曲线和指标表的自包含 HTML 报告；
- 20 个单元测试，覆盖核心交易规则、5 年预测模拟和 Streamlit 页面交互。

> 仅供学习研究，不构成任何投资建议。回测收益不代表未来表现，5 年模拟只是假设性情景。

**在线体验链接（部署后填写）**：`https://________________.streamlit.app`

> 还没有部署？完整步骤见 [docs/STREAMLIT_DEPLOY.md](docs/STREAMLIT_DEPLOY.md)。部署成功后把上面的占位符替换成 Streamlit 给你的真实链接即可。

---

## 快速开始

### 0. 安装依赖

需要 Python 3.11+（推荐 3.12；Streamlit 1.68 要求 >= 3.11）。

```bash
cd a-share-research
pip install -r requirements.txt
```

依赖：`pandas`、`numpy`、`pyarrow`、`baostock`、`streamlit==1.68.0`、`plotly==7.2.0`。前四个用于数据和回测，后两个用于 Web 界面与交互式图表。

> 当前工作区已把依赖解压到项目内的 `.pylibs/`，脚本会自动把它加入 `sys.path`；在全新环境里按上面的 `pip install -r requirements.txt` 安装即可。

### 最省事（Windows）：双击 `run.bat`

项目的真实数据、合成数据和报告已经生成好，第一次使用可以直接查看 `reports/demo/report.html`。如果要重新运行，双击项目根目录的 `run.bat`，会出现一个中文菜单：

```text
  1. 运行真实数据回测（2020-2024，默认参数）
  2. 下载/更新演示股票池数据（baostock，联网，较慢）
  3. 运行单元测试
  4. 生成合成数据并回测（离线）
  5. 打开真实数据回测报告
  6. 启动本地 Web 界面（Streamlit，浏览器访问）
  0. 退出
```

按数字序号再回车即可。`run.bat` 会自动寻找可用的 Python 并保持窗口不关闭，适合不熟悉命令行的用户。也可以带参数直接执行：

```bat
run.bat backtest
run.bat tests
run.bat synthetic
run.bat open
run.bat web
```

`run.bat` 调用同目录的 `run.ps1`，不需要手动修改执行策略；如果你的机器没有 PowerShell（极少见），请按下面的方式手动执行命令。

### 方式 A：真实数据（baostock，需要联网）

```bash
python scripts/download_baostock.py --universe demo --start 2019-01-01 --end 2024-12-31
python scripts/run_backtest.py --data-dir data/daily --start 2020-01-01 --end 2024-12-31 --out reports/demo
```

数据保存在 `data/daily/{code}.parquet`，基准沪深 300 保存在 `data/benchmark/sh.000300.parquet`。

`demo` 股票池是 16 只当前大市值的股票，**存在幸存者偏差**，只适合练习，不要据此得出"策略有效"的结论。也可以换成：

```bash
# 当前沪深 300 成分股（当前成分同样有幸存者偏差），只取前 30 只
python scripts/download_baostock.py --universe hs300 --limit 30 --skip-existing

# 自定义股票
python scripts/download_baostock.py --universe custom --codes sh.600519,sz.000001

# 指定日期时点的全部 A 股（速度慢，建议先 --limit 试验）
python scripts/download_baostock.py --universe all --as-of 2024-12-31 --limit 100
```

### 方式 B：合成数据（完全离线）

```bash
python scripts/make_synthetic_data.py
python scripts/run_backtest.py \
    --data-dir data/synthetic/daily \
    --benchmark data/synthetic/benchmark/sh.000300.parquet \
    --out reports/synthetic
```

合成数据包含停牌、一字涨跌停、ST、创业板/科创板等样本，用于验证规则和演示流程；**不是真实市场数据**。

### 运行测试

```bash
python -m unittest discover -s tests -v
```

### 查看报告

打开 `reports/demo/report.html`（或 `reports/synthetic/report.html`）。同目录还会输出：

| 文件 | 内容 |
|---|---|
| `report.html` | 自包含 HTML 报告：指标、净值/回撤图、参数与规则说明 |
| `equity.csv` | 每日净值、收益、换手、成本、现金权重、基准净值 |
| `positions.csv` | 每日收盘后的持仓权重 |
| `trades.csv` | 逐笔调仓记录（日期、股票、方向、权重变化、成交额） |
| `metrics.json` | 全部指标与运行参数（方便程序读取） |

---

## Web 应用（Streamlit）

`app.py` 把回测引擎和 5 年收益模拟封装成一个**任何人都可以打开使用的单页网页**：无需注册登录，选股票、调参数、看回测、看未来 5 年情景。

### 本地启动

- **最简单**：双击 `run.bat`，输入 `6` 回车（启动 Streamlit 后，在浏览器打开 `http://localhost:8501`；在终端按 `Ctrl+C` 停止）；
- 或者命令行：`run.bat web`；
- 已按 `requirements.txt` 安装依赖的环境也可以直接执行：

```bash
streamlit run app.py
```

当前工作区的依赖位于 `.pylibs/`，`run.bat web` 会自动设置 `PYTHONPATH` 并调用正确的 Python 解释器，不需要手动配置。

### 页面里能做什么

- **侧边栏**：多选股票（默认选中内置 16 只 A 股）；选择回测起止日期；调整短/长均线窗口、目标持仓数、动量窗口、调仓频率、是否剔除 ST。改动参数后主页面自动重算。
- **历史回测结果**：累计收益、年化收益、最大回撤、夏普比率、年化波动、基准年化、年化超额、年化换手与交易成本；策略 vs 沪深 300 净值图、回撤图；完整指标表、费用假设、最近调仓记录、每日数据 CSV 下载。
- **未来 5 年收益模拟**：对回测期的策略每日收益（已扣成本）做有放回抽样，模拟 3,000 条路径 × 1,260 个交易日（5 × 252）；展示 P10 / P50 / P90、正收益概率、P5–P95 区间和扇形分位带。
- **方法与声明**：回测规则、已知简化、模拟假设与局限，以及显眼的“课程作业，不构成投资建议”声明。

### 默认参数下的 5 年情景示例

基于 2020-01-02 ~ 2024-12-31 的默认回测（策略日收益样本 1,211 个；3,000 条路径；随机种子 42）：

| 分位 | 5 年累计收益 | 对应年化 |
|---|---:|---:|
| 悲观 P10 | -25.68% | -5.76% |
| 中位 P50 | +70.11% | +11.21% |
| 乐观 P90 | +293.14% | +31.49% |

模拟的 5 年正收益概率为 79.63%；P5–P95 区间约 -41.53% ~ +414.62%。这些数字只是对历史日收益的随机重排，**不是对真实未来的预测**，可靠性不应用于任何实际决策。

### 部署成公开链接

完整步骤（含 GitHub、Streamlit Community Cloud 的每一个点击）见 [docs/STREAMLIT_DEPLOY.md](docs/STREAMLIT_DEPLOY.md)。简要流程：

```text
推送代码到 GitHub 公开仓库
  → share.streamlit.io 用 GitHub 登录
  → Create app → Yup, I have an app
  → Repository / Branch=main / Main file path=app.py
  → Advanced settings → Python 3.12
  → Deploy → 得到 https://<你的子域名>.streamlit.app
```

---

## 常用回测命令

```bash
# 查看所有参数
python scripts/run_backtest.py --help

# 改均线参数、持仓数、调仓频率
python scripts/run_backtest.py --fast 10 --slow 30 --top-n 10 --rebalance M

# 不剔除 ST；关闭基准
python scripts/run_backtest.py --include-st --no-benchmark

# 调整成本
python scripts/run_backtest.py --commission 0.00025 --slippage 0.001 --initial-cash 500000
```

默认参数：20/60 日双均线、目标持仓数 5 只、20 日动量排序、每周调仓、剔除 ST、信号日停牌不入选、次日开盘成交、初始资金 100 万元（用于最低佣金与成交额换算）。目标持仓数和单票权重上限都由目标权重表决定；如果某只股票因停牌/跌停卖不出去，实际持仓数可能暂时超过目标值。成本默认：佣金 0.03%（双边、最低 5 元）、滑点 0.05%（双边）、印花税（卖出，2023-08-28 前 0.1% / 之后 0.05%）、过户费（双边，2022-04-29 前 0.002% / 之后 0.001%）。

---

## 项目结构

```text
a-share-research/
├─ README.md
├─ requirements.txt
├─ app.py            # Streamlit 单页 Web 应用（回测 + 5 年收益模拟）
├─ run.bat           # Windows 一键菜单入口（双击运行）
├─ run.ps1           # 菜单与命令封装（由 run.bat 调用）
├─ .streamlit/
│  └─ config.toml    # 浅色主题、关闭使用统计
├─ docs/
│  └─ STREAMLIT_DEPLOY.md   # 部署到 Streamlit Community Cloud 的详细步骤
├─ quant/
│  ├─ data.py        # baostock 下载 / Parquet 读取 / 股票池解析
│  ├─ backtest.py    # A 股回测引擎（核心）
│  ├─ forecast.py    # 未来 5 年收益的蒙特卡洛模拟
│  ├─ metrics.py     # 绩效指标
│  └─ report.py      # CSV/JSON/HTML 报告
├─ strategies/
│  └─ dual_ma.py     # 双均线 + 动量示例策略
├─ scripts/
│  ├─ download_baostock.py     # 下载真实数据
│  ├─ make_synthetic_data.py   # 生成离线合成数据
│  └─ run_backtest.py          # 一键回测 + 报告
├─ tests/
│  ├─ test_backtest_rules.py   # 交易规则测试
│  ├─ test_metrics_data.py     # 指标与代码处理测试
│  ├─ test_forecast.py         # 5 年模拟测试
│  └─ test_app_smoke.py        # Streamlit 页面交互冒烟测试
├─ data/
│  ├─ daily/         # 真实行情 Parquet（下载后生成）
│  ├─ benchmark/     # 基准指数 Parquet
│  ├─ synthetic/     # 合成数据
│  └─ universe.csv   # 股票代码与名称
└─ reports/          # 回测报告
```

---

## 回测约定（务必先读）

这些约定同时写在 `quant/backtest.py` 的模块文档里。

1. **信号时点**：目标权重第 t 行表示"第 t 日收盘后产生的目标"，在第 t+1 个交易日**开盘**执行。策略使用截至 t 日收盘已知的信息。
2. **调仓语义**：目标权重表中整行都是 NaN 表示"该日不调仓"；只要该行有任意非 NaN，就触发一次再平衡，**未填写的股票视为目标权重 0**。所以策略只需要在周/月末填写一行，其余日期留空。如果想继续持有一只股票，就需要在该行填上它的目标权重。
3. **T+1**：每个交易日只在开盘调仓一次；在第 t 日开盘买入的股票最早在第 t+1 日开盘才能卖出，因此自动满足 T+1。卖出所得资金在当日开盘即可用于买入。
4. **只做多、无杠杆**：目标权重负值截断为 0；权重和超过 1 时按比例缩放；单票权重上限由 `max_weight` 控制（默认 1）。下单时先卖后买，现金不足时按比例缩减买单。
5. **区间起点**：每次回测从所选区间第一天的收盘净值 1.0、空仓开始，第一天不交易。因此 `--start` 之前的长历史只用于均线预热，不会带入持仓。
6. **涨跌停**：
   - 主板（含原中小板）10%，主板 ST/*ST 5%；
   - 创业板、科创板 20%（创业板 2020-08-24 之前 10%；改革前创业板 ST 为 5%）；
   - 北交所 30%；
   - 涨跌停价 = 未复权前收盘价 × (1 ± 幅度)，四舍五入到 0.01 元；
   - 开盘价等于涨停价时禁止买入、等于跌停价时禁止卖出。如果只是盘中触及涨跌停、开盘并未封板，则允许成交——这是有意采用的保守/简化处理，并非逐笔撮合。
7. **停牌**：`tradestatus != 1` 的股票不能买卖；停牌期间估值价格保持不变（开盘价用前收盘价代替）。
8. **价格口径**：信号和收益用**后复权**价格；涨跌停判断用**未复权**开盘价。后复权相当于假设分红送转再投资。
9. **成本**：先卖后买，按当日成交额计算佣金、印花税、过户费和滑点，从组合净值中扣除（近似按比例由现金/持仓承担）。佣金率为 0 时不触发最低 5 元佣金。
10. **基准**：默认自动寻找 `data/benchmark/sh.000300.parquet`，报告里策略和基准都从区间起点归一为 1.0；基准为价格指数，不包含股息。

> 这些约定会影响回测结果。换一个平台（如 rqalpha、backtrader）时，请先对齐成交时点、成本、涨跌停和复权口径，再比较收益曲线。

---

## 数据字段说明

每个 `data/daily/{code}.parquet` 的字段：

| 字段 | 含义 |
|---|---|
| `date` | 交易日 |
| `code` | 股票代码，如 `sh.600519` |
| `open` / `high` / `low` / `close` | 未复权 OHLC |
| `preclose` | 交易所口径的前收盘价（用于涨跌停计算） |
| `volume` / `amount` / `turn` | 成交量、成交额、换手率 |
| `tradestatus` | 1=正常交易，0=停牌 |
| `pct_chg` | 涨跌幅（百分数，1.23 表示 +1.23%） |
| `is_st` | 当日是否 ST（1/0） |
| `adj_factor` | 后复权因子 |
| `adj_open` / `adj_high` / `adj_low` / `adj_close` | 后复权 OHLC |

数据来源：[baostock](https://www.baostock.com/)。免费数据源的数据质量和可用性有限：可能出现停牌日字段为空、复权因子跳变、个别交易日缺失等情况；请把数据质量检查当作研究的一部分。

### 用 DuckDB 快速查看 Parquet（可选）

```bash
pip install duckdb
python -c "import duckdb; print(duckdb.sql(\"select code, count(*) n, min(date) start, max(date) end from read_parquet('data/daily/*.parquet') group by code\").df())"
```

---

## 已知简化与局限

这是一个学习用 MVP，以下内容**没有**建模：

- 5 年“预测”是假设未来日收益分布与回测期相同的有放回 bootstrap，忽略市场状态变化、波动率聚集和尾部相关性；它不是对真实未来的预测；
- 整手取整（100 股 / 科创板 200 股等）、资金可取时点、T+1 的融券/ ETF 差异；
- 新股上市前几日无涨跌幅限制、盘中临时停牌、退市整理期等特殊制度；
- 盘口撮合、成交量/成交额约束、涨跌停排队与盘中开板；目前用"开盘是否封板"作为能否成交的近似；
- 分红送转的现金到账、红利税、配股、可转债等公司行动；
- 历史时点的指数成分股、退市股票（存在幸存者偏差）；
- 财务数据的披露时点（本项目目前只用行情数据；以后加因子时必须使用 point-in-time 数据）；
- 融券做空、杠杆、冲击成本与容量限制（滑点是固定比例）；
- 真实节假日日历（合成数据只用工作日；真实数据使用 baostock 的交易日）；
- 交易制度的历史变化（如佣金最低标准、IPO 首日规则），除印花税/过户费/创业板涨跌幅外未做精细切换。

这些正是后续可以继续深入的方向：

1. 先自己改参数、改调仓频率，读懂 `equity.csv` 和 `trades.csv`；
2. 在 `strategies/` 中写自己的策略，保持"信号在 T 日收盘、T+1 开盘成交"的约定；
3. 加入因子研究（RankIC、分层回测、换手、行业中性）；
4. 加入整手取整、成交量限制、滚动样本外；
5. 用 rqalpha/backtrader 跑同一策略，对比差异并写复盘报告。

---

## 如何验证没有未来函数

- 引擎在循环中取用的是 `targets[t-1]`，在第 t 日开盘才交易；代码见 `quant/backtest.py::run_backtest`。
- 示例策略只使用 `rolling` 均线和 `pct_change`，信号日当天收盘后才能计算；停牌/ST 过滤也使用信号日当天的状态。
- 测试直接断言：

```text
信号日当天净值不变
→ 次日开盘才成交
→ 涨停买不进 / 跌停卖不出 / 停牌不能卖
→ 次日可正常再尝试
→ 成本、最低佣金、权重归一化
```

运行 `python -m unittest discover -s tests -v` 可以复现这些断言。以后自己加策略时，建议至少写一个"把未来价格改掉、信号日附近结果不应变化"的回归测试。

---

## 示例结果

> 以下数字会随参数、数据区间、下载时点和成本假设变化，只用于说明报告长什么样。

### 合成数据（12 只股票，2020-01-02 ~ 2023-12-29，初始参数）

| 指标 | 数值 |
|---|---:|
| 累计收益 | 60.17% |
| 年化收益 | 12.08% |
| 年化波动 | 17.56% |
| 夏普比率 | 0.74 |
| 最大回撤 | -30.21% |
| 年化单边换手率 | 10.25x |
| 年化交易成本 | 2.67% |
| 基准年化收益 | 12.28% |
| 年化超额收益 | -0.20% |

对随机生成的合成数据做策略评价没有实际意义，这里只是展示工具链的输出。

### 真实数据

下载完成后运行：

```bash
python scripts/run_backtest.py --data-dir data/daily --start 2020-01-01 --end 2024-12-31 --out reports/demo
```

在本项目随附的演示数据（baostock，16 只当前大市值股票，2019-01-02 ~ 2024-12-31）上，以默认参数（20/60 双均线、目标持仓 5 只、20 日动量、每周调仓、剔除 ST、2020-01-02 ~ 2024-12-31）运行，得到：

| 指标 | 数值 |
|---|---:|
| 累计收益 | 63.54% |
| 年化收益 | 10.78% |
| 年化波动 | 28.96% |
| 夏普比率 | 0.50 |
| 最大回撤 | -54.97% |
| 年化单边换手率 | 14.39x |
| 年化交易成本 | 3.63% |
| 基准年化收益（沪深 300 价格指数） | -1.11% |
| 年化超额收益 | 11.89% |
| 信息比率 | 0.69 |

完整结果见 `reports/demo/report.html`。再次提醒：`demo` 股票池是**当前**大市值股票，存在明显的幸存者偏差，且本期只有 5 年、策略参数也没有做样本外检验；这些数字只用于验证工具链，不构成任何策略有效的证据。

---

## 后续可扩展的方向

- **策略**：横截面动量、反转、低波动、双均线参数网格；
- **因子研究**：单因子 RankIC、分层回测、多因子合成、行业中性；
- **组合与风险**：等风险、波动率目标、止损、行业/个股权重约束；
- **执行**：整手取整、VWAP/TWAP、成交量限制、冲击成本模型；
- **研究工程**：实验记录、滚动样本外、多策略批量对比、Notebook/Streamlit 展示；
- **数据**：接入更多数据源、财务数据按公告日 point-in-time 入库、退市股历史。

---

## 常见问题

**`python` 命令不可用或找不到模块？**
请确认使用的是一个真实的 Python 解释器（不是 Windows Store 的占位程序），并在项目根目录执行脚本；如果缺少 `quant` 模块，检查是否在 `a-share-research/` 目录下，或直接使用 `scripts/` 下的脚本（它们会自动把项目根目录加入 `sys.path`）。

**双击 `run.ps1` 提示"禁止运行脚本"？**
请改为双击 `run.bat`。`run.bat` 已经用 `-ExecutionPolicy Bypass` 调用 `run.ps1`，不会受默认执行策略影响。

**`run.bat web` 启动后怎么打开页面？**
在浏览器访问 `http://localhost:8501`；如果端口被占用，以终端里 Streamlit 打印的 Local URL 为准。在这个终端窗口按 `Ctrl+C` 停止服务。网页首次加载需要 1–3 秒（读取行情和缓存）。

**在线部署后网页报 `ModuleNotFoundError` 或找不到数据？**
先确认 GitHub 仓库根目录有 `requirements.txt` 与 `app.py`，且 `data/daily/*.parquet`、`data/benchmark/sh.000300.parquet`、`data/universe.csv` 已提交；再查看 Streamlit Cloud 右侧日志。部署步骤和排错见 [docs/STREAMLIT_DEPLOY.md](docs/STREAMLIT_DEPLOY.md)。

**`No module named 'pyarrow'`？**
执行 `pip install -r requirements.txt`；本项目用 Parquet 存储行情。

**baostock 下载很慢/个别股票失败？**
免费数据源有频率限制和网络波动。重跑时加 `--skip-existing`；股票池太大可以先加 `--limit 30`；也可以先用合成数据跑通流程。

**为什么净值曲线一开始是平的？**
因为长均线需要 `slow_window` 个交易日预热，预热期的目标权重为全现金。也可以在下载时把 `--start` 提前，回测时用更晚的 `--start`。

**为什么回测结果和别的平台不一样？**
先核对成交时点（收盘还是次日开盘）、复权口径、涨跌停规则、成本、调仓频率和股票池。回测平台之间没有天然统一的默认约定。

**可以拿来做实盘吗？**
不建议。这个项目没有实盘执行、风控、撮合、监控，也不是投资建议；它只是帮助你理解回测原理和 A 股交易规则的学习工具。
