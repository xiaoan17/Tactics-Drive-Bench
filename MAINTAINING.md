# Tactics-Drive-Bench 维护与交接指南（给作者与未来 Agent）

本文是仓库的**唯一维护交接入口**。任何接手本项目（新增模型、改指标、改网页、更新数据包）的 agent，开始工作前请先完整阅读本文、`CONTRIBUTING.md`、`DATA_LICENSE.md` 以及根目录 `README.md`。

## 1. 项目在哪里维护

| 角色 | 位置 | 说明 |
|---|---|---|
| **本机公开仓库工作区** | `/Users/anbc/All_in_AI/Tactics-Drive-Bench` | 独立 Git 仓库（与论文仓库完全分开），默认分支 `main`，推送即触发 CI 和 Pages 自动部署 |
| **公开 GitHub 仓库** | <https://github.com/xiaoan17/Tactics-Drive-Bench> | 远端唯一权威源（owner：`xiaoan17`），代码 MIT、衍生数据 CC BY 4.0 |
| **在线榜单与帕累托页** | <https://xiaoan17.github.io/Tactics-Drive-Bench/> | 由 `.github/workflows/pages.yml` 从 `docs/` 自动部署到 GitHub Pages |
| **离线单文件网页** | `docs/TacticsDriveBench-Standalone.html` | 由 `tools/make_standalone.py` 生成，CSS/JS/JSON 全内嵌，可直接双击打开 |
| **原始榜单 JSON** | `docs/data/leaderboard.json`（及同名 `leaderboard.js`） | **生成物**，由 `tactics_bench.scoring.build_leaderboard` 从 `results/` 生成，禁止手工编辑 |
| **主会话原始 Bench 工作区（仅重新构建数据时需要）** | 本机 `/Users/anbc/.t3/worktrees/8_Anbc_博士毕业论文/t3-8162b591-6a9005cb7bb722d4/exports/ch6_route_external_20261226_build/driving_arena/Tactics-Drive-Bench` | 注意：`exports/` 不在论文 Git 追踪内，且位于 T3 临时工作区中，可能被清理；正式跑榜**不需要**它 |
| **上游 Bench 远端持久备份（3090）** | `sstp162:/home/data1/Anbc_Save/2026_Anbc_DR/TacticsNet_Arena/Tactics-Drive-Bench` | 含 `Quality-19`、`referee`、`maps`、`missions`、`Input-Filter` 等持久目录（已实测存在） |

**与论文主仓的关系**：本仓库独立于 `xiaoan17/phd-thesis`，不走论文仓的 `dev` PR 流程，也不改动论文 `.tex`、锁定区块、模型权重或正式数据划分。日常维护直接在本仓库分支开发，推 `main` 或提本仓库 PR 均可。

## 2. 当前榜单收录范围（Hurong-30）

主榜目前有 8 个参赛条目和 1 个参考条目。

| run_id | 模型 | 类别 |
|---|---|---|
| `llm-gpt-6-3-astra-low` | GPT-6.3 Astra (low) | 云端 LLM API |
| `llm-kimi-k3-2-flash-low` | Kimi K3.2 Flash (low) | 云端 LLM API |
| `rule-hl-drive-v14` | [HL-Drive v14](examples/hl_drive_v14/) | 本地规则策略 |
| `textdrive-v021` | TextDrive (v0.2.1) | 本地 LLM |
| `llm-step5-low` | Step 5 (low) | 云端 LLM API |
| `llm-kimi-k3-1-pro-low` | Kimi K3.1 Pro (low) | 云端 LLM API |
| `llm-deepseek-flash-none` | DeepSeek V4.1 Flash (none) | 云端 LLM API |
| `rule-cv-c2` | 匀速外推 CV (C2 跟踪) | CV 基线 |
| `log_reference` | Human Log Reference | 实测 Log（非参赛参考，固定显示在榜单底部，不占名次） |

**明确不收录**：RiskPlan、GameFormer、沿线跟随 Follow、静止停车 Stop（这些目录已被作者要求移除，`tools/import_baselines.py` 也只保留 TextDrive / CV / Log）。后续若要新增上榜条目，优先新增 **LLM 模型**。

Pareto 图默认选 `llm_api`（云端 LLM）。[全部参赛方法](https://xiaoan17.github.io/Tactics-Drive-Bench/?scope=competitors&logx=1#pareto-card) 用 `competitors`，含本地 TextDrive、HL-Drive 和 CV。横轴只计 API 费用。Human Log 和未核验的预览仅在 `all` 视图展示，不参与前沿计算。

## 3. 目录与生成物职责（最容易踩坑的地方）

```text
tactics_bench/                # 核心包：纯 Python 标准库，严禁引入 numpy/shapely/torch 强依赖
  geometry.py / metrics.py    # OBB 距离与走廊判定、CLS* 与 3s 滑窗（与主会话 Replay 0.0 误差）
  tracker.py                  # C2KinematicSmoothTracker 纯 Python 版（与 v0.2.1 误差 ~1e-12 m）
  stabilize.py                # v0.2.1 因果交通滤波
  pack.py / arena.py          # 输入包读取、20s 40 次重规划闭环、观测隔离
  prompt.py                   # LLM 文本编码（仅用当前/过去观测）、JSON 解析与 CV 回退
  scoring.py                  # 轨迹重放验证、成本与回执核验、cohorts 汇总、Pareto、build_leaderboard
benchmarks/hurong-30-v2026.1228/  # 30 景公开输入、道路边界、本地裁判和 manifest.json
examples/hl_drive_v14/        # 冻结版本与适配器，复跑此示例需要 NumPy
results/<run_id>/             # 正式提交：submission.json、episodes.jsonl、traces.json.gz（LLM 另有 cost_receipt.json）
outputs/<run_id>/             # LLM 原始回执：calls.jsonl.gz（每次 prompt 原文 + 模型原始响应 + usage + ID）
runs_local/                   # 本地断点续跑中间目录（已在 .gitignore，绝不提交）
docs/                         # GitHub Pages 静态站点（零外部 CDN）
  index.html / app.js / styles.css
  data/leaderboard.json/.js   # 生成物
  TacticsDriveBench-Standalone.html  # 生成物
  assets/*.png                # README 预览图（Chrome 无头截图，见第 6 节）
```

## 4. 常见维护任务的标准流程

### 4.1 新增一个云端 LLM 模型（最常见）

统一用公开运行器跑 **30 个准入场景（`--cohort permitted`，30 × 40 = 1,200 次规划）**。未覆盖全部场景的提交会产生 `leaderboard_eligible=false`，不能上主榜排名。

```bash
cd /Users/anbc/All_in_AI/Tactics-Drive-Bench
python3 tools/run_llm_arena.py \
  --endpoint http://127.0.0.1:3425/v1/chat/completions \
  --model "<网关模型ID>" --name "<干净的LLM模型名>" --short-label "<图上短标签>" \
  --effort low --run-id llm-<短名> --cohort permitted --concurrency <并发> \
  [--input-price <每百万输入USD> --output-price <每百万输出USD>]  # 网关 /models 无 pricing 时必填
```

- **断点续跑**：按 Ctrl+C 或超时后，用相同 `--run-id` 重新执行同一命令，已完成场景会自动跳过。
- **实测踩坑经验（2026-12-28）**：
  - 网关 `http://127.0.0.1:3425` 是用户本机 Magpie 网关；只传纯驾驶合成文本 prompt，不要传任何密钥。
  - Step 5 `stepfun-cn/step-5`：平台并发硬上限约 5，客户端用 `--concurrency 4` 最稳；`low` 档延迟中位约 2.7s。`step-5` 不建议盲目上 `max`（每请求延迟可达百秒级）。
  - DeepSeek `deepseek/deepseek-flash`：`none` 档极快极稳（中位 0.6s）；`low` 档在 2026-12-28 实测上游 502 过半，接入前先用单请求确认上游健康。
  - MiniMax `minimax-cn/MiniMax-M4`：`low` 档仍大量推理（均值 20–55s/请求，且长推理空回复 502 多），本次因耗时与预算主动放弃；后续如重试请先小样本试跑。
  - Kimi `volcengine/kimi-k3-1-pro-261024` 的 `low` 档单景可能约 6–20 分钟，并发 10 较合适，跑完前确认没有半途中断。
- **算精确子集成本与网关实计回执**：
  ```bash
  python3 tools/update_cohort_costs.py        # 从 runs_local 写 cohort_cost_usd（core/permitted 精确值）
  python3 tools/reconcile_gateway_costs.py    # 按 response_id 匹配 magpie usage，写 cost_receipt.json 与 gateway_recorded_usd
  ```
  （这两个脚本依赖本机 `runs_local` 和 `magpie` CLI；若是其他协作者远程提 PR，只需保证 `submission.json` 的 `usage × pricing = total_usd` 和 `traces.json.gz` 可重放，CI 会自动通过。）

### 4.2 改完提交后的固定收尾四步（顺序不要换）

```bash
python3 -m tactics_bench build-leaderboard    # 生成 docs/data/leaderboard.json/.js 并清理孤立逐景文件
python3 tools/generate_readme.py              # 更新 README.md 榜单、全部参赛前沿和云端表格
python3 tools/make_standalone.py              # 生成离线单文件 HTML
python3 tools/verify_public_pack.py          # 全量轨迹重放 + 裁判 CLS* 重算 + 成本核对（本地必须通过再 push）
python3 -m unittest discover -s tests -v     # 单元测试
```

然后检查 `git status --short` 不要漏掉 `README.md` 或 `docs/data/`（常见失误就是只 `git add results/` 忘了 `README.md`），一并提交推送。

### 4.3 与 GitHub Actions 机器人提交的 Git 同步规则

`pages.yml` 部署时会自动在 `main` 上生成一条 `[skip ci]` 提交并刷新 `docs/data` 和单文件 HTML。因此本地连续推送时要注意：

1. 每次 push 前先 `git fetch origin main`；若本地工作区干净且无未推送冲突提交，执行 `git pull --rebase origin main`。
2. 如果 `docs/data/leaderboard.*` 或 `TacticsDriveBench-Standalone.html` 出现 rebase 冲突，**不要手改生成物**：`git rebase --abort`，执行 `git reset --soft origin/main` 保留最新工作区，重跑 4.2 的四步生成命令后，把改动一次性作为一个干净提交推到 `origin/main`。
3. 只改文档且不需要触发 Pages 重建时，提交信息末尾加 `[skip ci]`。改了 `results/`、`tactics_bench/` 或 `docs/` 的提交，推完后用 `gh api repos/xiaoan17/Tactics-Drive-Bench/actions/runs?head_sha=$(git rev-parse HEAD)` 确认 `Validate Benchmark & Submissions` 和 `Deploy Leaderboard to GitHub Pages` 都为 `success`，并用 `curl https://xiaoan17.github.io/Tactics-Drive-Bench/data/leaderboard.json` 核对线上条目。

### 4.4 更新预览图（README 两张图）

当榜单模型增删或图表样式大改后，重新生成 `docs/assets/pareto_preview.png` 和 `leaderboard_preview.png`（网页内置 `?embed=pareto` / `?embed=table` 纯卡片模式）：

```bash
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
"$CHROME" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=2 --window-size=1220,740 \
  --screenshot=docs/assets/pareto_preview.png "file://$PWD/docs/index.html?embed=pareto&scope=competitors&logx=1"
"$CHROME" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=2 --window-size=1380,680 \
  --screenshot=docs/assets/leaderboard_preview.png "file://$PWD/docs/index.html?embed=table&scope=competitors"
```

## 5. 红线与数据许可

1. **评分口径不可偷改**：`CLS*` 公式（接触或越廊整景清零；45/35/20 权重；`ds/max(2, ds_log)`、`cmin/1.5`、`jerk/4.1`）与 `v0.2.1` C2 执行器参数与主会话对齐。改公式等于另建赛道，必须换 `track` 名称并在 README 明示。
2. 主榜 `permitted` 固定为 Hurong-30 全部 30 景。17 景准入组和 7 景核心组属于已归档的 Hurong-19。严禁根据模型成绩删场景。
3. **禁止泄漏未来**：规划器只能读 `arena` 传入的 `obs`；公开 `inputs/` 不得写入 `background` / `logged` 未来字段（`verify_public_pack.py` 会检查）。LLM prompt 只用 `tactics_bench/prompt.py` 从当前观测生成。
4. **许可与隐私**：代码 MIT；SWIFTraj 衍生局部矢量化数据 CC BY 4.0（须保留 `DATA_LICENSE.md` 与 `README` 署名）。不上传航拍原图/视频，不上传任何 API Key（CI 有正则扫描），`.gitignore` 中的 `runs_local/` 不提交。
5. **论文隔离**：绝不为了修公开榜单去改 `xiaoan17/phd-thesis` 的 `.tex` 或锁定区块。

---

## 6. 可直接复制给接手 Agent 的 Prompt 模板

> 把下面这段整段发给任何新会话（Codex / Claude Code / pi 等均可）：

```text
你接手维护我们的公开自动驾驶评测基准 Tactics-Drive-Bench（Tactics-Drive-Bench，不是论文主仓本身）。

【工作位置】
- 本地仓库路径：/Users/anbc/All_in_AI/Tactics-Drive-Bench（独立 Git 仓库，主分支 main）
- GitHub 仓库：https://github.com/xiaoan17/Tactics-Drive-Bench （账号 xiaoan17，本机 gh 已登录）
- 在线榜单：https://xiaoan17.github.io/Tactics-Drive-Bench/ （push main 后由 GitHub Actions 自动部署）

【开工前必读】
先 cd 到本地仓库，依次阅读 MAINTAINING.md（维护与交接总纲，最重要）、README.md、CONTRIBUTING.md、DATA_LICENSE.md，然后执行 git fetch origin main 并确认与远端同步、git status 干净。

【当前收录口径（作者已定）】
以第 2 节和 results/ 的正式提交为准。Human Log Reference 为非参赛参考行，放榜单底部。不要重新加入 RiskPlan、GameFormer、Follow、Stop，除非我明确要求。帕累托图默认范围保持云端 LLM API（llm_api），全部参赛方法选 competitors。

【技术约束】
1. 评测核心包 tactics_bench/ 只能用 Python 标准库，禁止引入 numpy/shapely/torch 强依赖。
2. CLS* 公式、C2 跟踪器参数（20s、0.5s 重规划、执行前5步）和样本准入（主榜 permitted 30 景）固定，不能按模型成绩挑场景，规划器严禁读取 referee/。
3. docs/data/leaderboard.json(.js)、docs/TacticsDriveBench-Standalone.html、README 的 AUTO 表格都是生成物，严禁手工改数字；改完结果或代码后按顺序执行：
   python3 -m tactics_bench build-leaderboard
   python3 tools/generate_readme.py
   python3 tools/make_standalone.py
   python3 tools/verify_public_pack.py
   python3 -m unittest discover -s tests -v
   全部本地通过后才能提交推送（注意把 README.md 和 docs/data/ 一起 git add）。
4. 新增云端 LLM 用 tools/run_llm_arena.py，固定 --cohort permitted（30 景全跑完才有效），用固定 prompts/llm_system_v1.txt，原始响应会落在 outputs/ 公开。需要子集精确成本和网关对账时运行 tools/update_cohort_costs.py 与 tools/reconcile_gateway_costs.py。
5. 不要提交任何 API Key，不要提交 runs_local/；衍生场景数据为 SWIFTraj CC BY 4.0，必须保留 DATA_LICENSE.md 署名，不得上传航拍图片。
6. 本仓库独立于论文仓 xiaoan17/phd-thesis，严禁改动论文 .tex、锁定区块、模型权重或正式数据划分。
7. pages.yml 会自动向 main 提交一条 [skip ci] 更新生成物。push 前注意 git pull --rebase，遇到生成物冲突用重跑生成命令覆盖解决而非手改；含结果/代码改动推送后，确认 GitHub 上 Validate 与 Deploy Pages 两个 workflow 都 success，并 curl 检查 https://xiaoan17.github.io/Tactics-Drive-Bench/data/leaderboard.json 已更新。

【本次具体任务】
<在这里写本次任务，如在 30 景主榜补测 XX 模型 low 档并上榜>
```
