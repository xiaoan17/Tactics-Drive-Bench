# Tactics-Drive-Bench

**Pure-trajectory, 20-second continuous closed-loop intersection benchmark — public inputs, outputs, scorer, leaderboard, and cost–CLS\* Pareto frontier.**

[![Validate Benchmark](https://github.com/xiaoan17/Tactics-Drive-Bench/actions/workflows/validate.yml/badge.svg)](https://github.com/xiaoan17/Tactics-Drive-Bench/actions/workflows/validate.yml)
[![License: MIT (code)](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE)
[![Data: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-lightgrey.svg)](DATA_LICENSE.md)

- **维护与交接指南（给作者与后续 Agent）**：[`MAINTAINING.md`](MAINTAINING.md)
- **在线榜单与帕累托交互页（GitHub Pages）**：<https://xiaoan17.github.io/Tactics-Drive-Bench/>
- **原始榜单 JSON**：<https://github.com/xiaoan17/Tactics-Drive-Bench/raw/main/docs/data/leaderboard.json>（网站亦可直接读取同目录 `data/leaderboard.json`）
- **English overview**: Tactics-Drive-Bench evaluates pure-trajectory motion planners in continuous 20 s closed-loop intersection driving. Planners output 30 global `(x, y)` positions at 10 Hz and are executed by a shared C2-continuous kinematic smooth tracker (`0.5 s` replanning, `40` replans per mission). Background traffic replays non-reactively from SWIFTraj recordings. Every official leaderboard entry is re-verified in CI by replaying its planning `previews` through the public C2 executor and re-scoring executed poses against the public referee (`CLS*`, collision, corridor departure, progress, jerk, mission completion) and recomputing API cost from recorded token usage.

> **中文简介**：本仓库是面向纯轨迹规划模型（含云端 LLM、本地规划模型与规则基线）的连续 20 秒交叉口闭环评测基准。当前主赛道已升级至 **`hurong-20s-v2026.1228`**（**30 个洁净、车号与时间窗互斥的交叉口任务：10 左转 + 10 直行 + 10 右转**，全部通过原始 SWIFTraj 四角零重叠、因果长轴航向对齐与缝隙闭合标注道路多边形核验；旧版 `hurong-19` 结果已冻结归档于 `archive/hurong-19/`）。评测协议固定重规划频率、跟踪器、参考引导线与非反应式交通回放，采用与第五章一致的 **CLS\*** 综合得分（并单列任务完成率、碰撞率、越界率、推进距离、jerk 与 3 秒滑窗 CLS\*），仓库同时修复了 LLM 提示词中将世界坐标速度误作自车系速度的缺陷。

### [全部参赛方法的 API 费用与 CLS* 前沿](https://xiaoan17.github.io/Tactics-Drive-Bench/?scope=competitors&logx=1#pareto-card)

各点按 30 景 API 总费用从低到高排列，依次给出方法、费用和 CLS*。只有当另一个参赛方法费用不高、得分不低，且至少一项更优时，该方法才会被排除。Human Log 仅供参考。零 API 费用仍有本地硬件、电力和开发成本。

<!-- AUTO:COMPETITORS:START -->
[HL-Drive v14](results/rule-hl-drive-v14/) · `$0.0000` · 18.38 → [Kimi K3.2 Flash (low)](results/llm-kimi-k3-2-flash-low/) · `$0.9766` · 18.81 → [Kimi K3.1 Pro (low)](results/llm-kimi-k3-1-pro-low/) · `$13.0005` · 20.19 → [GPT-6.3 Astra (low)](results/llm-gpt-6-3-astra-low/) · `$28.9668` · 40.43
<!-- AUTO:COMPETITORS:END -->

[![Cost–CLS* Pareto frontier](docs/assets/pareto_preview.png)](https://xiaoan17.github.io/Tactics-Drive-Bench/?scope=competitors&logx=1#pareto-card)

![Leaderboard preview](docs/assets/leaderboard_preview.png)

## 1. 当前榜单（主榜 · 30 个洁净场景 `hurong-20s-v2026.1228`）

表格由 `tools/generate_readme.py` 直接从已核验的 `results/` 生成；**CI 禁止手工篡改汇总数字**。点击 `docs/index.html` 可切换指标、样本组、查看帕累托前沿或拖入你自己的 `submission.json` 实时预览排名。

<!-- AUTO:LEADERBOARD:START -->
| Rank | Model / Configuration | Type | CLS* ↑ | 3s CLS* ↑ | Col. ↓ | Off. ↓ | Completion ↑ | Δs (m) | Jerk ↓ | API Cost ($) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | GPT-6.3 Astra (low) | Cloud LLM | 40.43 | 73.05 | 26.7% | 20.0% | 96.7% | 131.8 | 0.90 | 28.967 |
| 2 | Kimi K3.1 Pro (low) | Cloud LLM | 20.19 | 52.22 | 53.3% | 20.0% | 93.3% | 117.1 | 1.02 | 13.000 |
| 3 | Kimi K3.2 Flash (low) | Cloud LLM | 18.81 | 47.86 | 70.0% | 16.7% | 83.3% | 109.0 | 1.05 | 0.977 |
| 4 | HL-Drive v14 | Rule | 18.38 | 44.76 | 53.3% | 30.0% | 53.3% | 103.9 | 1.01 | 0 (local) |
| 5 | Step 5 (low) | Cloud LLM | 10.32 | 40.30 | 80.0% | 16.7% | 63.3% | 101.9 | 1.14 | 3.462 |
| 6 | TextDrive v0.2.1 | Local LLM | 9.75 | 24.58 | 70.0% | 23.3% | 10.0% | 45.9 | 1.13 | 0 (local) |
| 7 | 匀速外推 CV (C2 跟踪) | Rule | 6.19 | 34.22 | 70.0% | 56.7% | 3.3% | 77.2 | 0.23 | 0 (local) |
| 8 | DeepSeek V4.1 Flash (none) | Cloud LLM | 2.97 | 41.31 | 90.0% | 26.7% | 90.0% | 124.1 | 0.99 | 0.421 |
| ref | Human Log Reference (non-competing) | Log | 58.27 | 72.24 | 0.0% | 0.0% | 100.0% | 145.4 | 55.09 | — |
<!-- AUTO:LEADERBOARD:END -->

[HL-Drive v14 源码和复跑方法](examples/hl_drive_v14/) · [30 景原始提交与轨迹](results/rule-hl-drive-v14/) · [展开线上详情](https://xiaoan17.github.io/Tactics-Drive-Bench/?scope=competitors&expand=rule-hl-drive-v14#leaderboard-card)

HL-Drive 在 CPU 上运行冻结的 NumPy 规则。其延迟统计覆盖本地 `plan(obs)` 调用，云端延迟统计覆盖 API 请求。两者的计时范围不同。任务完成率允许途中发生碰撞或越界，展开榜单行可查看同时满足完成、无碰撞、无越界的场景数。

## 2. 云端 LLM 实测与成本—性能明细（主榜 30 景）

下表的星号仅比较云端 LLM，与网站默认视图一致。使用 `python3 -m tactics_bench pareto` 可重放提交并计算全部参赛方法的前沿。

成本提供两个透明口径：① **Formula Cost（统一横轴口径）**：token `usage` × 网关 `/v1/models` 公示 `pricing` 单价，任何模型都可按统一规则复算；② **Gateway-Recorded Cost（网关实计）**：逐请求响应 ID 与本地 Magpie 网关用量记录 1:1 匹配后的实际计费求和（回执存于各条目 `cost_receipt.json`）。两者差异来自网关内部计费单价与公示单价表的细微差别。单次请求延迟中位数、CV 回退次数和全部原始响应均公开可核查。

<!-- AUTO:PARETO:START -->
| Model (short label) | API Model Route | Effort | Formula Cost (30 scenes, USD) | Gateway-Recorded Cost (USD) | Cost / 1k episodes ($) | Median Latency (s) | CLS* | 3s CLS* | Pareto |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| DeepSeek V4.1 Flash (none) | `deepseek/deepseek-flash` | none | $0.4212 | $0.8424 | $14.04 | 0.92 | 2.97 | 41.31 | ★ |
| Kimi K3.2 Flash (low) | `kimi-code-cn/k3.2-flash` | low | $0.9766 | $0.9766 | $32.55 | 1.68 | 18.81 | 47.86 | ★ |
| Step 5 (low) | `stepfun-cn/step-5` | low | $3.4618 | $3.4618 | $115.39 | 2.42 | 10.32 | 40.30 |  |
| Kimi K3.1 Pro (low) | `volcengine/kimi-k3-1-pro-261024` | low | $13.0005 | $8.5152 | $433.35 | 10.16 | 20.19 | 52.22 | ★ |
| GPT-6.3 Astra (low) | `nmfuture/gpt-6.3-astra` | low | $28.9668 | $28.9668 | $965.56 | 6.05 | 40.43 | 73.05 | ★ |
<!-- AUTO:PARETO:END -->

## 3. 零依赖快速开始（Python ≥ 3.9 标准库）

评分器与评测环境**不依赖 NumPy、Shapely 或 PyTorch**，clone 后可直接运行：

```bash
git clone https://github.com/xiaoan17/Tactics-Drive-Bench.git
cd Tactics-Drive-Bench

# 1) 运行内置基线（cv / follow / stop）在指定场景或全部 30 景
python3 -m tactics_bench run --policy follow --scene all --out /tmp/tdb-follow --model-name "Follow Baseline"
python3 -m tactics_bench score /tmp/tdb-follow

# 2) 运行你自己的策略文件（实现 plan(obs) -> 30x2 全局 XY 点）
python3 -m tactics_bench run --policy my_policy.py --scene all --out results/my-policy --model-name "My Policy" --model-kind rule

# 3) 从 results/ 重新生成网页数据与 JSON
python3 -m tactics_bench build-leaderboard
open docs/index.html        # 支持 file:// 直接离线打开，也可部署到任意静态服务器

# 4) 本地启动静态服务器（含逐场景展开图等全部功能）
python3 -m http.server 8000 --directory docs
```

### 接入云端 LLM（OpenAI 兼容接口）

统一使用仓库公开的固定系统提示词 `prompts/llm_system_v1.txt` 和结构化文本场景编码 `tactics_bench/prompt.py`。LLM 输出当前自车坐标系下未来 3 秒的 6 个路径点（间隔 0.5 s），评测端插值为 30 点后交给统一的 C2 跟踪器执行。JSON 解析失败时执行 CV 回退并在榜单中公开统计回退次数。

```bash
export OPENAI_API_KEY=...    # 或使用 LLM_API_KEY（切勿提交到 git）
python3 tools/run_llm_arena.py \
  --pack benchmarks/hurong-30-v2026.1228 \
  --endpoint https://api.example.com/v1/chat/completions \
  --model your-model-id --name "Your LLM Name" --effort low \
  --run-id llm-your-model --cohort all --concurrency 6 \
  --input-price 2.0 --cached-price 0.2 --output-price 8.0
```

运行器支持断点续跑，产出 `results/<run_id>/`（提交与逐景轨迹）和 `outputs/<run_id>/calls.jsonl.gz`（全部原始提示与响应回执）。

## 4. 评测协议、CLS\* 与准入规则

### 4.1 闭环与跟踪

- **时长与频率**：20.0 s 闭环执行（10 Hz，200 个执行步）；每 0.5 s 重规划一次，每次输出 30 个全局坐标点，执行前 5 步（0.5 s）后滚动回填。
- **共享执行器**：`C2KinematicSmoothTracker`（`dt=0.1`，曲率上限 `0.23 m⁻¹`，纵向加/减速幅值上限 `3.0 m/s²`，横向加速度上限 `4.5 m/s²`，合力上限 `6.0 m/s²`，未额外施加 jerk 硬限幅）。锚定当前速度与上一执行步加速度，严格因果。
- **环境交通**：背景车辆按实测日志非反应式回放，不响应自车动作；模型可见的邻车历史采用与主会话 `v0.2.1` 一致的因果滤波（`tactics_bench/stabilize.py`），每轮选取当前 50 m 内最近的至多 16 辆车。
- **任务完成**：自车需先正向穿过指定进口断面，再正向穿过目标出口断面，驶出方向与目标航向误差 ≤ 45°、位移超过 0.15 m，且继续沿出口法向越过断面至少 1 m。完成率单列，不直接并入 CLS*。

### 4.2 改版升级要点（`hurong-20s-v2026.1228` 相对旧版 `hurong-19`）

- **原始四角几何与因果航向修复**：旧版 `hurong-19` 使用 `hypot(u,v) > 0.6` 时的速度方向推导航向，导致低速静止车出现高达 `88°` 的横摆伪影（如 `C4_R vid=23`）。`hurong-20s-v2026.1228` 直接在 `referee/` 保存 SWIFTraj 原始 `ground_corners` 供纯 Python SAT 判碰，并从四角长轴 + 因果滞回恢复车身 `yaw`（全量 856,859 车帧最大偏差 `0.002°`、中心偏差 `0.06 mm`）。
- **真实标注道路多边形边界**：6 个有底图路口（`C4/D1/D2/E1/E2/E3`）均改用缝隙闭合后的 F1 标注道路多边形判定越界（`road_boundaries/<site>.json`），取代旧版 `±3.5 m` 代理走廊。
- **均衡且独立的 30 景洁净主集**：固定 `10 左转 + 10 直行 + 10 右转`（覆盖 6 站 12 条路线、`support ≥ 3`），车号与时间窗严格互斥，人类回放 `0%` 碰撞、`0%` 越界、`100%` 完成（`CLS* = 58.27`，3s `CLS* = 72.24`）。
- **LLM 提示词坐标系修复**：修复了 `tactics_bench/prompt.py` 中将世界坐标系速度误传作自车坐标系速度的缺陷。
- **CLS\* 公式说明**：维持 `45/35/20` 权重与碰撞/越界清零；因真实路口净距通常 `< 1.5 m` 且原始 10 Hz 检测框存在帧间抖动（影响 `Human Log` 原始 `jerk`），理论 `100` 分为理想上限，`Human Log Reference` 实测参考分约 `58.27`（若 `jerk=0` 为 `78.27`）。

### 4.3 样本集说明

| Pack / Cohort | 场景数 | 规则 |
|---|---:|---|
| `hurong-30-v2026.1228`（当前主榜） | **30** | 10L / 10S / 10R；原始四角全 210 帧零重叠、严格道路内、完成于 `[0.5, 19.5] s`、`guide` 余量 `≥ 2 m` |
| `hurong-19`（归档于 `archive/hurong-19/`） | 17/19 | 旧版 `v0.2.1` 冻结复现集（含 `source_overlap` 与低速航向瑕疵） |

## 5. 公开输入、输出与防篡改验证

```text
benchmarks/hurong-30-v2026.1228/
  manifest.json          # 场景清单、准入分层、协议参数、全部文件 SHA-256
  inputs/<scene>.json    # 模型可见输入：矢量地图、任务断面、参考引导线、初始 10 帧自车历史（不含未来真值）
  referee/<scene>.json.gz# 本地裁判：完整背景回放与实测推进参考（规划器禁止读取）
results/<run_id>/
  submission.json        # 模型信息、协议、usage/pricing/cost、各 cohort 汇总指标
  episodes.jsonl         # 逐场景 CLS* 及分项指标
  traces.json.gz         # 40 次规划 preview 与 201 个执行位姿（供 CI 重放）
outputs/<llm_run_id>/
  calls.jsonl.gz         # 每次 LLM 调用的原始 prompt 文本、原始响应、usage、延迟与 SHA-256
```

CI（`.github/workflows/validate.yml`）对每个 PR 自动执行 `python3 tools/verify_public_pack.py`：

1. 校验全部公开场景文件 SHA-256 与 `manifest.json` 一致，并检查 `inputs/` 不含未来字段；
2. 从 `traces.json.gz` 的 `previews` 用公开 C2 跟踪器重新执行轨迹，核对与上报执行位姿一致（误差 `< 1e-6`），再用裁判重算 20 s CLS*、碰撞和越廊；
3. 用 `usage × pricing` 重算美元成本，并核对 `docs/data/leaderboard.json` 与重新计算的结果完全一致；
4. 扫描是否误提交 API 密钥。

> **信任模型说明**：公开仓库附带本地裁判与轨迹回放验证，可防汇总数字篡改并保证协议一致性；完全防止恶意伪造轨迹本身或操纵本地评测，仍需未来的服务端隐藏测试集评测。当前所有公开成绩均提供可追溯的原始 LLM 回执供人工复核。

## 6. 仓库结构

```text
tactics_bench/         # 纯 Python 标准库评测包（几何、C2 跟踪、因果滤波、CLS*、回放、成本与 Pareto）
schemas/               # scenario_input / submission / episode JSON Schema
tools/                 # 数据包导出、LLM 运行器、基线导入、README 同步与整仓核验脚本
benchmarks/hurong-30-v2026.1228/  # 公开场景输入包与本地裁判
examples/hl_drive_v14/ # 冻结规划器和观测适配器，单独依赖 NumPy
results/               # 各模型标准提交（含 LLM 与本地基线）
outputs/               # LLM 原始请求与响应回执（gzip JSONL）
docs/                  # GitHub Pages 静态站点（无外部 CDN，支持 file:// 与在线部署）
tests/                 # 标准库 unittest 单元测试
```

## 7. 数据来源、许可与引用

- **数据来源**：场景衍生自 **SWIFTraj Hurong Intersections**（Zenodo DOI [`10.5281/zenodo.18616239`](https://doi.org/10.5281/zenodo.18616239)，上游代码仓库 [`XinkaiJi/SWIFTraj-Digital-Twin`](https://github.com/XinkaiJi/SWIFTraj-Digital-Twin)）。Zenodo 元数据登记许可证为 **CC BY 4.0**；本仓库仅共享局部米制坐标下的 20 s 衍生矢量化任务切片与指标结果，**不包含航拍图片或视频**。原始完整数据的下载请尊重上游 Zenodo 的申请授权流程。详见 [DATA_LICENSE.md](DATA_LICENSE.md)。
- **代码许可**：MIT License（[LICENSE](LICENSE)）。
- **引用规则**：使用本基准或衍生场景数据时，请同时引用 [`CITATION.cff`](CITATION.cff) 与以下两篇 SWIFTraj 源论文：

```bibtex
@article{Han2026,
  author  = {Yu Han and Xinkai Ji and Chen Qian and Le Zhang and Ying Yang and Pan Liu},
  title   = {The Swarm Intelligence Freeway--Urban Trajectories (SWIFTraj) Dataset -- Part I: Dataset Description and Applications},
  journal = {Communications in Transportation Research},
  volume  = {6},
  number  = {3},
  pages   = {9640035},
  year    = {2026},
  url     = {https://www.sciopen.com/article/10.26599/COMMTR.2026.9640035},
  doi     = {10.26599/COMMTR.2026.9640035}
}

@article{Ji2026,
  author  = {Xinkai Ji and Pan Liu and Ying Yang and Yu Han},
  title   = {The Swarm Intelligence Freeway--Urban Trajectories (SWIFTraj) Dataset -- Part II: A Graph-Based Approach for Trajectory Connection},
  journal = {Communications in Transportation Research},
  volume  = {6},
  number  = {3},
  pages   = {9640036},
  year    = {2026},
  url     = {https://www.sciopen.com/article/10.26599/COMMTR.2026.9640036},
  doi     = {10.26599/COMMTR.2026.9640036}
}
```
