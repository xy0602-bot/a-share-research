# 部署到 Streamlit Community Cloud 并生成公开链接

本文把「本地能跑的 `app.py`」变成老师、同学可以直接打开的公开链接：

```text
https://<你的子域名>.streamlit.app
```

> 这份指南按 2026-12-21 的 Streamlit 官方文档整理，界面文字可能随版本略有变化。官方参考：
> - [Quickstart（注册与登录）](https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/quickstart)
> - [Deploy your app（选择仓库与入口文件）](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
> - [App dependencies（requirements.txt）](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies)
> - [Share your app（公开/私有与复制链接）](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app)
> - [Manage your app（日志、休眠、重启）](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)
> - [Upgrade Python（部署后不能直接改 Python 版本）](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/upgrade-python)

**重要前提**：部署必须使用你自己的 GitHub 和 Streamlit 账号。助手无法替你登录、授权或创建公开链接；但本项目的部署文件已经准备好，你按下面做就能拿到链接。

---

## 0. 完成后的样子

- GitHub 上有一个**公开仓库**，根目录包含 `app.py`、`requirements.txt`、`data/` 等；
- Streamlit Community Cloud 里有一个 Public app，地址形如 `https://ashare-quant-demo.streamlit.app`；
- 任何人用浏览器打开链接即可使用，无需注册、无需安装 Python；
- 你每次把新代码 push 到 GitHub 的 `main` 分支，云端应用几乎实时自动更新；
- 仓库是公开的，所以从它部署的 app 默认也是公开的（若仓库是私有的，app 默认私有）。

---

## 1. 上线前先在本地确认一次

在项目根目录 `a-share-research/` 打开终端或 PowerShell：

```powershell
# 启动本地网页；然后在浏览器打开 http://localhost:8501
.\run.bat web

# 另开一个终端运行测试
.\run.bat tests
```

- 在浏览器打开 `http://localhost:8501` 后应该看到：蓝色标题区、左侧参数面板、右侧历史回测结果（默认累计收益约 63.54%）和未来 5 年模拟（默认中位情景约 +70.11%）。
- 修改股票、均线窗口、调仓频率后页面应能重新计算，不出现红色报错。
- 测试全部通过（当前 20 个）。
- 按 `Ctrl+C` 停止本地服务。

> 当前工作区的依赖已经装在 `.pylibs/`，所以要用 `run.bat web` 启动（它会自动设置 `PYTHONPATH`）。
> 如果是你在另一台电脑上、已经按 `requirements.txt` 用 pip 安装过依赖，也可以直接 `streamlit run app.py`。
> 本地手动启动时如果遇到 `server.port does not work when global.developmentMode is true`，加参数：
> `streamlit run app.py --global.developmentMode false`。

### 准备上传哪些文件

必须上传（保持相对路径）：

```text
app.py
requirements.txt
.streamlit/config.toml
quant/          （尤其 quant/forecast.py）
strategies/
data/daily/*.parquet                  （16 只股票）
data/benchmark/sh.000300.parquet
data/universe.csv
```

建议一起上传：`README.md`、`docs/`、`tests/`、`scripts/`、`run.bat`、`run.ps1`、`reports/`、`data/synthetic/`、`data/download_meta.json`。
**不要上传**：`.pylibs/`、`.tmp/`、`.webtmp/`、`.appwheels/`、`.piptmp/`、`.venv/`、`__pycache__/`。它们已经在 `.gitignore` 里，Git/GitHub Desktop 会自动忽略。

> 数据总大小约 3.6 MB，报告约 1 MB；只要不上传 `.pylibs/`，GitHub 普通仓库完全够用。

---

## 2. 把代码放到 GitHub 公开仓库

### 2.1 注册 / 登录 GitHub

没有账号的话，在 [github.com](https://github.com) 注册一个（验证邮箱）；已有账号直接登录。

### 2.2 新建空仓库

1. 登录 GitHub，点击右上角 **+** → **New repository**。
2. 填写：
   - **Repository name**：`a-share-research`（也可以叫别的，但要记住名字）；
   - **Description**（可选）：`金融工程课程作业：A股量化回测与5年收益模拟`；
   - 选择 **Public**；
   - **不要**勾选 Add a README file、Add .gitignore、Choose a license —— 本地项目已有这些文件，勾选后首次 push 容易冲突。
3. 点 **Create repository**。

### 2.3 推送本地代码（三选一）

#### 方法 A：Git 命令行（推荐有 Git 的电脑）

先在项目根目录确认 Git 可用：

```powershell
git --version
```

如果提示找不到命令，先安装 [Git for Windows](https://git-scm.com/download/win)（一路默认下一步即可），然后重新打开 PowerShell。
在本项目根目录执行（把 `<你的GitHub用户名>` 换成自己的用户名）：

```powershell
git init
git add .
git commit -m "Course project: A-share quant backtest and 5-year return simulation"
git branch -M main
git remote add origin https://github.com/<你的GitHub用户名>/a-share-research.git
git push -u origin main
```

- 首次 push 会弹出浏览器要求登录 GitHub（Git Credential Manager），按提示授权即可。
- 如果此前已经初始化过 Git，不要重复 `git init`；直接 add / commit / push。
- 如果远程仓库建错了名字，把上面的仓库地址换成实际地址。
- 如果仓库不是空的（例如之前点过创建 README），先按 GitHub 页面上的提示处理；最简单是删掉空仓库再新建，或用 `git pull --rebase origin main` 后再 push。

> 说明：当前这台工作电脑的 PowerShell 环境里没有安装 `git`，如果在这台机器上操作，请用下面方法 B 或 C，或者先安装 Git。

#### 方法 B：GitHub Desktop（不想敲命令）

1. 安装并登录 [GitHub Desktop](https://desktop.github.com/)。
2. 菜单 **File → Add local repository…**，选择本地的 `a-share-research` 文件夹。
3. 若提示不是 Git 仓库，点 **create a repository**，然后填写名称并创建。
4. 在左下角填写 commit message（如 `Course project`），点 **Commit to main**。
5. 点 **Publish repository**，**取消勾选 Keep this code private**（即公开），然后 **Publish repository**。

#### 方法 C：网页上传

1. 打开新建的 GitHub 仓库，点 **Add file → Upload files**。
2. 把下面的**文件和文件夹**从资源管理器拖进页面（不要拖 `.pylibs`、`.tmp` 等）：
   `app.py`、`requirements.txt`、`.streamlit`、`quant`、`strategies`、`data`、`scripts`、`tests`、`docs`、`README.md`、`run.bat`、`run.ps1`、`reports`、`.gitignore`。
3. 在 Commit changes 里写说明，选择 **Commit directly to the main branch**，点 **Commit changes**。
4. 如果浏览器一次拖入整个文件夹失败，就分几次上传（建议先 `app.py`、`requirements.txt`、`quant`、`strategies`、`data`）。

### 2.4 检查仓库内容与可见性

1. 刷新 GitHub 仓库页面，确认根目录能看到 `app.py`、`requirements.txt`，并且存在：
   - `quant/`
   - `strategies/`
   - `data/daily/`（16 个 `.parquet` 文件）
   - `data/benchmark/sh.000300.parquet`
   - `data/universe.csv`
2. 确认 **没有** `.pylibs/`、`.tmp/`、`.webtmp/`。
3. 确认仓库是公开的：**Settings → General → 拉到最下面 Danger Zone**，应显示公开；如果是 Private，点 **Change repository visibility → Change to public**（或先部署后在 app 设置里改为公开）。

---

## 3. 登录 Streamlit Community Cloud

1. 打开 [share.streamlit.io](https://share.streamlit.io)。
2. 点 **Continue to sign-in** → **Continue with GitHub** → 用 GitHub 账号登录并授权。
3. 按页面提示填写账号信息（account information），点 **I accept**。
4. 如果左上角 Workspaces 提示未连接 GitHub：点开工作区下拉 → **Connect GitHub account** → 按提示点 **Authorize streamlit**，允许访问你的公开仓库。

> Streamlit Community Cloud 免费，用 GitHub 账号登录即可，不需要服务器或信用卡。

---

## 4. 创建并部署应用（拿到链接的关键步骤）

1. 在 [share.streamlit.io](https://share.streamlit.io) 的工作区右上角，点 **Create app**。
2. 页面问 "Do you already have an app?" 时，点 **Yup, I have an app**（不要选模板）。
3. 填写三个部署字段：
   - **Repository**：`<你的GitHub用户名>/a-share-research`（从下拉里选，或手动输入）；
   - **Branch**：`main`；
   - **Main file path**：`app.py`。
   - 如果下拉看不到自己的仓库：先确认仓库是 Public 并且已授权；也可以直接点 **Paste GitHub URL**，粘贴你仓库里的 app.py 链接：
     `https://github.com/<你的GitHub用户名>/a-share-research/blob/main/app.py`
   - **App URL**（可选）：自定义子域名，例如 `ashare-quant-demo`；若已被占用，换一个带数字的。之后访问地址是 `https://<子域名>.streamlit.app`（随时可在 App settings 中改子域名）。
4. 点 **Advanced settings**（建议做）：
   - **Python version**：选择 **3.12**（官方文档说明默认也是 3.12，但请确认）；
   - **Secrets**：留空，本应用不需要任何密钥；
   - 点 **Save** 关闭弹窗。
5. 点 **Deploy**。
6. 等待构建和启动（首次通常 2–5 分钟）：
   - 右侧会显示 Cloud logs（构建日志）；会依据 `requirements.txt` 自动安装 `streamlit==1.68.0`、`plotly==7.2.0`、`pandas`、`numpy`、`pyarrow`、`baostock` 等；
   - 看到页面出现，且地址栏变成 `https://<子域名>.streamlit.app` 即部署成功。
7. 复制公开链接：
   - 直接复制浏览器地址栏；或点应用右上角 **Share → Copy link**。
   - 把这个链接填到 [README.md](../README.md) 顶部的「在线体验链接」占位符，也放进课程提交页面/PPT。

> 说明：部署后 Python 版本不能直接原地修改。如果选错版本，需要按官方文档删除应用并重新部署（自定义子域名可以重新使用）。

---

## 5. 验收测试（照着逐项打勾）

- [ ] 用**无痕/隐私窗口**打开链接（不登录 GitHub 或 Streamlit）能直接看到页面；
- [ ] 用**手机流量**打开一次，不要只测自己的电脑；
- [ ] 默认页面显示指标卡、净值/回撤图、未来 5 年分位带图；默认累计收益约 **63.54%**、年化约 **10.78%**，与本地一致；
- [ ] 点击股票多选框，改成 `贵州茅台（sh.600519）`，页面重算且无报错；
- [ ] 把短均线改成 10、长均线改成 30、调仓改成「每月」，结果更新；
- [ ] 把短均线改到比长均线大，页面显示友好错误提示（不会出现 Python 红色堆栈）；
- [ ] 页面底部能清楚看到「课程作业 · 不构成投资建议」声明；
- [ ] 把链接发给一位同学，确认对方能打开；
- [ ] 截图、并录一段 2–3 分钟演示视频，作为链接休眠或校园网不稳定时的备用材料。

**关于休眠**：Streamlit 官方文档说明，免费 Community Cloud 应用连续 **12 小时无人访问会进入休眠**。访问休眠应用的人会看到提示，点击 **"Yes, get this app back up!"** 即可唤醒（任何有查看权限的人都可以点），等几十秒后会恢复。演示或提交前，最好自己先打开一次；并在提交说明里写一句「首次打开如遇休眠，请点击唤醒按钮」。

**关于资源**：Community Cloud 免费额度约为 0.078–2 核 CPU、690 MB–2.7 GB 内存、50 GB 存储。本项目只有 16 只股票、数据约 3.6 MB，计算量很小，正常不会超限。

---

## 6. 部署之后怎么更新

- 修改本地代码/README → 再 commit、push 到 GitHub `main` 分支。
- 普通代码改动通常会**几乎实时**反映在线上；如果改了 `requirements.txt`，云端会自动重新安装依赖，需要多等几分钟。
- 查看运行日志和重启：打开你的应用（需要登录有写权限的账号）→ 页面右下角 **Manage app** → 查看日志；日志菜单里可以 **Reboot app**、下载日志。
- 如果改了 GitHub 仓库名/入口文件路径：Streamlit 的部署会找不到，需要相应调整设置或重新部署。
- 修改自定义网址/公开或私有：在工作区对应 app 的 **Settings** 中调整；从公开仓库部署的 app 默认是公开的，直接发链接即可。

---

## 7. 常见问题与排查

| 现象 | 原因与处理 |
|---|---|
| Create app 时看不到仓库 | 仓库不是 Public；或 Streamlit 未获授权。确认 Public 后刷新；必要时点 Paste GitHub URL；或重新连接 GitHub 授权 |
| 部署日志报 `ModuleNotFoundError: streamlit / plotly / ...` | 根目录缺少 `requirements.txt` 或没提交。确认 `app.py`、`requirements.txt` 在仓库最外层（与 app.py 同级）并已 push；云端会自动重装依赖，必要时 Reboot |
| 启动时报找不到 `data/daily/...` | `data/` 没上传，或文件夹结构不对。必须是 `data/daily/*.parquet`、`data/benchmark/sh.000300.parquet`、`data/universe.csv`；Linux 区分大小写，注意路径拼写 |
| 日志报 `No module named 'quant'` | `quant/`、`strategies/` 没有提交，或 app.py 没在最外层。确认仓库根目录结构与本地一致 |
| 应用一直停在 Installing / 加载 | 首次安装依赖需要时间。等 2–5 分钟并刷新；查看 Manage app 日志；可 Reboot app 重试 |
| 打开看到 Zzzz 休眠页面 | 点 **"Yes, get this app back up!"** 唤醒；等几十秒。免费实例 12 小时无访问会休眠 |
| 别人打不开 / 要求登录 | 仓库或应用是私有的。把仓库设为 Public；或在 App settings → Sharing 里设为 public；必要时移除私有 viewer 限制后重试 |
| 想改 Python 版本 | 部署时在 Advanced settings 选择的版本之后不能直接改；需删除 app 后重新部署并重新选择版本 |
| 本地启动报 `server.port does not work when global.developmentMode is true` | 本地手动安装的 Streamlit 处于开发模式。用 `run.bat web`，或 `streamlit run app.py --global.developmentMode false`；云端不受影响 |

---

## 8. 交作业前的最终清单

- [ ] 公开链接（`https://...streamlit.app`）已粘贴到 README 顶部和提交文档；
- [ ] GitHub 仓库公开，README 写明：项目简介、运行方法、**在线体验链接**、5 年预测方法与局限；
- [ ] 演示视频（3–5 分钟）：打开链接 → 选股票/参数 → 回测指标与图 → 5 年情景模拟 → 讲清楚「情景模拟不是真实预测」；
- [ ] PPT/报告包含：系统架构图、数据来源（baostock）、回测规则（T+1、涨跌停、停牌、成本）、5 年蒙特卡洛方法、默认结果截图、已知局限与免责声明；
- [ ] 截图与视频备份保存好，演示当天可以离线展示；
- [ ] 不要在公开页面写「推荐买入」「保证收益」「稳赚」等字样；页面已写明仅供课程演示、不构成投资建议。
