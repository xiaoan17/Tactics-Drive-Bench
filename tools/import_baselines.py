#!/usr/bin/env python3
"""Import verified main-session baselines and run C2-tracked rule baselines into results/."""
import argparse
import gzip
import io
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from tactics_bench.pack import BenchPack
from tactics_bench.arena import track_c2, run_closed_loop, score_trajectory
from tactics_bench.baselines import POLICIES
from tactics_bench.scoring import public_episode_record, write_episodes_jsonl, cohorts_for_episodes


def save_traces(path, traces):
    raw = json.dumps(traces, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(path, "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as gz:
            gz.write(raw)


def write_run(pack, run_id, model, config, cost, extra_meta, eps, traces, out_root):
    out = Path(out_root) / run_id
    out.mkdir(parents=True, exist_ok=True)
    write_episodes_jsonl(out / "episodes.jsonl", eps)
    save_traces(out / "traces.json.gz", traces)
    cohorts = cohorts_for_episodes(eps, pack.manifest["admission"])
    sub = dict(
        schema_version="1.0",
        track=pack.manifest["track"],
        run_id=run_id,
        model=model,
        config=config,
        cost=cost,
        metrics=cohorts.get("permitted") or cohorts["all_in_run"],
        cohorts=cohorts,
        episodes_file="episodes.jsonl",
        traces_file="traces.json.gz",
        source=extra_meta,
    )
    (out / "submission.json").write_text(json.dumps(sub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {run_id}: permitted CLS*={sub['metrics']['cls']:.3f}, col={sub['metrics']['collision_rate']:.3f}, off={sub['metrics']['off_corridor_rate']:.3f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="Local Tactics-Drive-Bench dir containing v0.2.1/runs")
    ap.add_argument("--out", default=str(ROOT / "results"))
    a = ap.parse_args()
    src = Path(a.source)
    pack = BenchPack()
    zero_cost = dict(basis="zero_api_local", total_usd=0.0, currency="USD", requests=0, usage=None, pricing=None)

    # Existing C2 closed-loop tracks from main session (19 scenes each)
    specs = [
        ("log_reference", "log", dict(name="Human Log Reference", family="Reference", kind="human_log"), "参考轨迹（非参赛）"),
        ("textdrive-v021", "text", dict(name="TextDrive (v0.2.1)", family="TextDrive", kind="local_llm"), "本文模型 v0.2.1 组合配置"),
        ("riskplan-v021", "risk", dict(name="RiskPlan (v0.2.1)", family="RiskPlan", kind="local_nn"), "稠密候选风险规划 v0.2.1"),
        ("gameformer-v021", "game", dict(name="GameFormer (v0.2.1)", family="GameFormer", kind="local_nn"), "博弈规划基线 v0.2.1"),
    ]
    for run_id, arm, model, label in specs:
        t0 = time.time()
        eps, traces = [], {}
        for k in pack.scenes:
            ref = pack.referee(k)
            if arm == "log":
                z = ref["logged"]
                previews = None
            else:
                saved = json.loads((src / "v0.2.1" / "runs" / arm / f"{k}_closed.json").read_text())
                previews = [c["preview"] for c in saved["calls"]]
                # Reconstruct via public C2 executor for guaranteed consistency
                hist = [list(x) for x in ref["history"]]
                for xy in previews:
                    st, _ = track_c2(hist, xy)
                    hist.extend(st)
                z = hist[9:]
            sc = score_trajectory(pack, k, z)
            eps.append(public_episode_record(k, sc, 0))
            traces[k] = dict(executed=z) if previews is None else dict(executed=z, previews=previews)
        config = dict(
            label=label if arm == "log" else model["name"],
            protocol_group="v0.2.1_C2_combined",
            tracker="C2KinematicSmoothTracker",
            replan_period_s=0.5,
            horizon_s=20.0,
            reanalyzed_from_main_session=True,
        )
        meta = dict(
            kind="reference_log" if arm == "log" else "imported_verified_run",
            reference_only=(arm == "log"),
            notes="由主会话 v0.2.1 已保存执行轨迹经公开评分器重算 CLS*。TextDrive 在 Apple M5 Pro MPS 推理，RiskPlan/GameFormer 在 RTX 3090 CPU 串行推理（各自报告，不作时延横比）。",
        )
        write_run(pack, run_id, model, config, zero_cost, meta, eps, traces, a.out)
        print(f"  ({time.time()-t0:.1f}s)")

    # Rule baselines under the exact C2 closed-loop executor
    for key, label in [("cv", "匀速外推 CV (C2 跟踪)"), ("follow", "沿线跟随 Follow (C2 跟踪)"), ("stop", "静止停车 Stop (C2 跟踪)")]:
        eps, traces = [], {}
        for k in pack.scenes:
            z, calls = run_closed_loop(pack, k, POLICIES[key], filter_traffic=True)
            sc = score_trajectory(pack, k, z)
            eps.append(public_episode_record(k, sc, 0))
            traces[k] = dict(executed=z, previews=[c["preview"] for c in calls])
        model = dict(name=label, family="RuleBaseline", kind="rule")
        config = dict(label=label, protocol_group="v0.2.1_C2_combined", tracker="C2KinematicSmoothTracker", replan_period_s=0.5, horizon_s=20.0)
        meta = dict(kind="public_simulation", notes="使用公开 arena.run_closed_loop 与 C2 跟踪器在公开输入包上直接运行。")
        write_run(pack, f"rule-{key}-c2", model, dict(config, label=label), zero_cost, meta, eps, traces, a.out)


if __name__ == "__main__":
    main()
