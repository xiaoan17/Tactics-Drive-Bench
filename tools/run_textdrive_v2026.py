#!/usr/bin/env python3
"""Run frozen TextDrive (v0.2.1) checkpoint on benchmarks/hurong-30-v2026.1228 (Apple MPS).

Invoke with the TextDrive venv Python (see v0.2.1/launch.sh):
  E=.../qwen_bev/experiments PYTORCH_ENABLE_MPS_FALLBACK=1 \
  .../arena20/local/venv/bin/python -u tools/run_textdrive_v2026.py
"""
import argparse
import gzip
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tactics_bench.arena import score_trajectory, track_c2
from tactics_bench.pack import BenchPack, make_observation, neighbor_history_frames
from tactics_bench.scoring import (
    cohorts_for_episodes,
    public_episode_record,
    verify_submission_dir,
    write_episodes_jsonl,
)
from tactics_bench.stabilize import Traffic

ACTION_CODES = {"Straight Ahead": 0, "Left Turn": 1, "Right Turn": 2, "FOLLOW_EXIT_ROAD": 0}


def save_traces(path, traces):
    raw = json.dumps(traces, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(path, "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as gz:
            gz.write(raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--v021-dir", required=True, help="Path to local Tactics-Drive-Bench/v0.2.1 dir")
    ap.add_argument("--pack", default=str(ROOT / "benchmarks" / "hurong-30-v2026.1228"))
    ap.add_argument("--run-id", default="textdrive-v021")
    ap.add_argument("--scene", default="all")
    a = ap.parse_args()

    v021 = Path(a.v021_dir).resolve()
    os.chdir(str(v021))
    sys.path.insert(0, str(v021 / "src"))

    # Import frozen TextDrive policy (verifies all model/source SHA-256 fingerprints on load)
    import text as td_text  # noqa: E402

    pack = BenchPack(a.pack)
    scenes = pack.scenes if a.scene == "all" else [s.strip() for s in a.scene.split(",") if s.strip()]
    work = ROOT / "runs_local" / f"{pack.manifest['track']}__{a.run_id}" / "scenes"
    work.mkdir(parents=True, exist_ok=True)

    todo = [s for s in scenes if not (work / f"{s}.json").exists()]
    print(f"TextDrive v0.2.1 on {pack.manifest['track']}: total={len(scenes)}, todo={len(todo)}", flush=True)

    for k in todo:
        t0 = time.monotonic()
        inp = pack.scene_input(k)
        ref = pack.referee(k)
        bg = ref["background"]
        hist = [list(z) for z in ref["history"]]
        traffic = Traffic()
        ctx = dict(ego=str(inp["ego_id"]), key=k, guide=pack.guide(k))
        engine = td_text.Policy(ctx)
        previews = []
        for j in range(40):
            t = j * 5
            filtered = traffic.until(bg, t + 9)
            obs = make_observation(pack, k, hist, bg, filtered, t)
            H = neighbor_history_frames(pack, k, hist, bg, filtered, t)
            act = ACTION_CODES[obs["nav"]["action"]]
            ret = engine.plan(H, act)
            xy = [[float(p[0]), float(p[1])] for p in ret["preview"]]
            exec_states, _ = track_c2(hist, xy)
            hist.extend(exec_states)
            previews.append(xy)
        executed = hist[9:]
        tmp = work / f".{k}.json.tmp"
        tmp.write_text(json.dumps(dict(scene=k, executed=executed, previews=previews), separators=(",", ":")), encoding="utf-8")
        tmp.replace(work / f"{k}.json")
        sc = score_trajectory(pack, k, executed)
        print(f"  [{k}] {time.monotonic()-t0:.1f}s | CLS*={sc['cls']:.2f} col={sc['col']} off={sc['off']} comp={sc['completed']}", flush=True)

    td_text.finish()

    if len(scenes) == len(pack.scenes):
        eps, traces = [], {}
        for k in pack.scenes:
            saved = json.loads((work / f"{k}.json").read_text(encoding="utf-8"))
            sc = score_trajectory(pack, k, saved["executed"])
            eps.append(public_episode_record(k, sc, 0))
            traces[k] = dict(executed=saved["executed"], previews=saved["previews"])
        out = ROOT / "results" / a.run_id
        out.mkdir(parents=True, exist_ok=True)
        write_episodes_jsonl(out / "episodes.jsonl", eps)
        save_traces(out / "traces.json.gz", traces)
        cohorts = cohorts_for_episodes(eps, pack.manifest["admission"])
        sub = dict(
            schema_version="1.0",
            track=pack.manifest["track"],
            run_id=a.run_id,
            model=dict(name="TextDrive (v0.2.1)", family="TextDrive", kind="local_llm"),
            config=dict(
                label="TextDrive (v0.2.1)",
                short_label="TextDrive v0.2.1",
                protocol_group="v2026.1228_C2_combined",
                tracker="C2KinematicSmoothTracker",
                replan_period_s=0.5,
                horizon_s=20.0,
            ),
            cost=dict(basis="zero_api_local", total_usd=0.0, currency="USD", requests=0, usage=None, pricing=None),
            metrics=cohorts["permitted"],
            cohorts=cohorts,
            episodes_file="episodes.jsonl",
            traces_file="traces.json.gz",
            source=dict(
                kind="local_mps_run",
                notes="Frozen TextDrive v0.2.1 checkpoint executed locally on Apple M5 Pro MPS directly on benchmarks/hurong-30-v2026.1228 with causal Traffic filter and C2 tracker.",
            ),
        )
        (out / "submission.json").write_text(json.dumps(sub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        v = verify_submission_dir(out, pack=pack)
        print(f"VERIFIED {a.run_id}: n={v['verification']['scenes_present']} CLS*={v['leaderboard_metrics']['cls']:.3f} 3s={v['leaderboard_metrics']['windows_3s_cls']:.2f} col={v['leaderboard_metrics']['collision_rate']:.3f} off={v['leaderboard_metrics']['off_corridor_rate']:.3f} comp={v['leaderboard_metrics']['completed_rate']:.3f}", flush=True)


if __name__ == "__main__":
    main()
