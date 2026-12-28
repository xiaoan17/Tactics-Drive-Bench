# Tactics-Drive-Bench

**Pure-trajectory, 20-second continuous closed-loop intersection benchmark — public inputs, outputs, scorer, leaderboard, and cost–CLS\* Pareto frontier.**

[![Validate Benchmark](https://github.com/xiaoan17/Tactics-Drive-Bench/actions/workflows/validate.yml/badge.svg)](https://github.com/xiaoan17/Tactics-Drive-Bench/actions/workflows/validate.yml)
[![License: MIT (code)](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE)
[![Data: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-lightgrey.svg)](DATA_LICENSE.md)

- **维护与交接指南（给作者与后续 Agent）**：[`MAINTAINING.md`](MAINTAINING.md)
- **在线榜单与帕累托交互页（GitHub Pages）**：<https://xiaoan17.github.io/Tactics-Drive-Bench/>
- **原始榜单 JSON**：<https://github.com/xiaoan17/Tactics-Drive-Bench/raw/main/docs/data/leaderboard.json>（网站亦可直接读取同目录 `data/leaderboard.json`）
- **English overview**: Tactics-Drive-Bench evaluates pure-trajectory motion planners in continuous 20 s closed-loop intersection driving. Planners output 30 global `(x, y)` positions at 10 Hz and are executed by a shared C2-continuous kinematic smooth tracker (`0.5 s` replanning, `40` replans per mission). Background traffic replays non-reactively from SWIFTraj recordings. Every official leaderboard entry is re-verified in CI by replaying its planning `previews` through the public C2 executor and re-scoring executed poses against the public referee (`CLS*`, collision, corridor departure, progress, jerk, mission completion) and recomputing API cost from recorded token usage.

> **中文简介**：本仓库是面向纯轨迹规划模型（含云端 LLM、本地规划模型与规则基线）的连续 20 秒交叉口闭环评测基准。评测协议固定重规划频率、跟踪器、参考走廊与非反应式交通回放，采用与第五章一致的 **CLS\*** 综合得分（并单列任务完成率、碰撞率、越廊率、推进距离、jerk 与 3 秒滑窗 CLS\*）。仓库提供可直接下载的矢量场景输入、逐次规划输出回执、零依赖纯 Python 评分器、Leaderboard 网页和“成本—CLS\*”帕累托前沿图。主榜默认在 **17 个通过起点重叠准入的场景（`permitted`）** 上排名；**7 个 `paired` 场景（`core`）** 作为核心子榜。

![Cost–CLS* Pareto frontier](docs/assets/pareto_preview.png)

![Leaderboard preview](docs/assets/leaderboard_preview.png)

## 1. 当前榜单（主榜 · 17 个准入场景 `permitted`）

表格由 `tools/generate_readme.py` 直接从已核验的 `results/` 生成；**CI 禁止手工篡改汇总数字**。点击 `docs/index.html` 可切换指标、样本组、查看帕累托前沿或拖入你自己的 `submission.json` 实时预览排名。

<!-- AUTO:LEADERBOARD:START -->
| Rank | Model / Configuration | Type | CLS* ↑ | 3s CLS* ↑ | Col. ↓ | Off. ↓ | Completion ↑ | Δs (m) | Jerk ↓ | API Cost ($) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | GPT-6.3 Astra (high) | Cloud LLM | 34.32 | 72.53 | 52.9% | 5.9% | 94.1% | 153.8 | 0.88 | 28.672 |
| 2 | TextDrive (v0.2.1) | Local LLM | 18.99 | 43.94 | 70.6% | 47.1% | 35.3% | 89.7 | 0.95 | 0 (local) |
| 3 | Step 5 (low) | Cloud LLM | 5.50 | 35.10 | 88.2% | 29.4% | 41.2% | 83.2 | 2.55 | 1.876 |
| 4 | Kimi K3.1 Pro (low) | Cloud LLM | 3.88 | 34.20 | 88.2% | 52.9% | 52.9% | 93.0 | 2.61 | 9.227 |
| 5 | DeepSeek (none) | Cloud LLM | 0.00 | 15.47 | 76.5% | 82.4% | 41.2% | 85.0 | 5.48 | 0.213 |
| 6 | Kimi K3.2 Flash (low) | Cloud LLM | 0.00 | 22.07 | 82.4% | 41.2% | 29.4% | 65.1 | 3.82 | 0.517 |
| 7 | 匀速外推 CV (C2 跟踪) | Rule | 0.00 | 15.33 | 64.7% | 100.0% | 17.6% | 88.4 | 0.19 | 0 (local) |
| ref | Human Log Reference (non-competing) | Log | 11.79 | 50.60 | 58.8% | 47.1% | 100.0% | 144.3 | 51.29 | — |
<!-- AUTO:LEADERBOARD:END -->

## 2. 云端 LLM 实测与成本—性能明细（主榜 17 景）

成本提供两个透明口径：① **Formula Cost（统一横轴口径）**：token `usage` × 网关 `/v1/models` 公示 `pricing` 单价，任何模型都可按统一规则复算；② **Gateway-Recorded Cost（网关实计）**：逐请求响应 ID 与本地 Magpie 网关用量记录 1:1 匹配后的实际计费求和（回执存于各条目 `cost_receipt.json`）。两者差异来自网关内部计费单价与公示单价表的细微差别。单次请求延迟中位数、CV 回退次数和全部原始响应均公开可核查。

<!-- AUTO:PARETO:START -->
| Model (short label) | API Model Route | Effort | Formula Cost (17 scenes, USD) | Gateway-Recorded Cost (USD) | Cost / 1k episodes ($) | Median Latency (s) | CLS* | 3s CLS* | Pareto |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| DeepSeek (none) | `deepseek/deepseek-flash` | none | $0.2129 | $0.4258 | $12.52 | 0.63 | 0.00 | 15.47 | ★ |
| Kimi K3.2 Flash (low) | `kimi-code-cn/k3.2-flash` | low | $0.5170 | $0.5170 | $30.41 | 1.71 | 0.00 | 22.07 |  |
| Step 5 (low) | `stepfun-cn/step-5` | low | $1.8763 | $1.8763 | $110.37 | 2.66 | 5.50 | 35.10 | ★ |
| Kimi K3.1 Pro (low) | `volcengine/kimi-k3-1-pro-261024` | low | $9.2265 | $7.0033 | $542.74 | 13.12 | 3.88 | 34.20 |  |
| GPT-6.3 Astra (high) | `nmfuture/gpt-6.3-astra` | high | $28.6716 | $28.6716 | $1686.56 | 12.54 | 34.32 | 72.53 | ★ |
<!-- AUTO:PARETO:END -->

## 3. 零依赖快速开始（Python ≥ 3.9 标准库）

评分器与评测环境**不依赖 NumPy、Shapely 或 PyTorch**，clone 后可直接运行：

```bash
git clone https://github.com/xiaoan17/Tactics-Drive-Bench.git
cd Tactics-Drive-Bench

# 1) 运行内置基线（cv / follow / stop）在指定场景或全部 19 景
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
  --endpoint https://api.example.com/v1/chat/completions \
  --model your-model-id --name "Your LLM Name" --effort low \
  --run-id llm-your-model --cohort permitted --concurrency 6 \
  --input-price 2.0 --cached-price 0.2 --output-price 8.0
```

运行器支持断点续跑，产出 `results/<run_id>/`（提交与逐景轨迹）和 `outputs/<run_id>/calls.jsonl.gz`（全部原始提示与响应回执）。

## 4. 评测协议、CLS\* 与准入规则

### 4.1 闭环与跟踪

- **时长与频率**：20.0 s 闭环执行（10 Hz，200 个执行步）；每 0.5 s 重规划一次，每次输出 30 个全局坐标点，执行前 5 步（0.5 s）后滚动回填。
- **共享执行器**：`C2KinematicSmoothTracker`（`dt=0.1`，曲率上限 `0.23 m⁻¹`，纵向加/减速幅值上限 `3.0 m/s²`，横向加速度上限 `4.5 m/s²`，合力上限 `6.0 m/s²`，未额外施加 jerk 硬限幅）。锚定当前速度与上一执行步加速度，严格因果。
- **环境交通**：背景车辆按实测日志非反应式回放，不响应自车动作；模型可见的邻车历史采用与主会话 `v0.2.1` 一致的因果滤波（`tactics_bench/stabilize.py`），每轮选取当前 50 m 内最近的至多 16 辆车。
- **任务完成**：自车需先正向穿过指定进口断面，再正向穿过目标出口断面，驶出方向与目标航向误差 ≤ 45°、位移超过 0.15 m，且继续沿出口法向越过断面至少 1 m。完成率单列，不直接并入 CLS*。

### 4.2 CLS* 指标定义

参考第五章综合得分公式，其中可行驶区域用本景参考引导折线两侧半宽 `3.5 m` 的缓冲走廊近似（因此记作开发口径 `CLS*`）：

```text
若任一步发生车身接触（Col）或越廊（Off），CLS* = 0
否则 CLS* = 45·clip(Δs / max(Δs_log, 2), 0, 1) + 35·clip(c_min / 1.5, 0, 1) + 20·clip(1 − j̄ / 4.1, 0, 1)
```

- `Δs` 为沿参考折线的投影弧长推进；`Δs_log` 为同窗口实测自车弧长推进（分母下限 2 m）；`c_min` 为评价步内对全部有效背景车的最小 OBB 净距（上限 50 m）；`j̄` 为纵向加速度绝对差分均值（jerk 归一化上限 `4.1 m/s³`）。
- 接触与越廊统计范围为第 1 至 200 个执行步。实测参考轨迹在矩形代理几何与走廊代理下也可能出现接触或越廊，因此 `Human Log Reference` 仅作非参赛对照展示。
- **边界声明**：CLS* 中的越廊与接触来自局部几何代理，不等同于法定车道压线、信号灯违规或真实事故责任；非反应式回放也不等同于交通流与自车实时博弈的响应式仿真。本基准适合比较纯轨迹规划器的闭环稳定性、交通流适应性与信息利用能力。

### 4.3 样本质量准入分层（固定规则，与模型成绩无关）

| Cohort | 场景数 | 规则 |
|---|---:|---|
| `permitted`（主榜默认） | **17** | 剔除接管瞬间已存在车框重叠的 `D1_L`、`E1_S`（`permitted == true`） |
| `core` | **7** | `eligibility == paired`：实测轨迹在矩形与原始四角两种几何下均能无接触行驶满 20 s |
| `all` / `all_in_run` | 19（或本次运行全集） | 含数据诊断场景，用于误差归因与几何敏感性分析 |

## 5. 公开输入、输出与防篡改验证

```text
benchmarks/hurong-19/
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
benchmarks/hurong-19/  # 公开场景输入包与本地裁判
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
