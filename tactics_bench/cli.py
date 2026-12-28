"""Command line interface for Tactics-Drive-Bench (stdlib only)."""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

from .pack import BenchPack, ROOT
from .arena import run_closed_loop, score_trajectory
from .baselines import POLICIES
from .scoring import (
    build_leaderboard, verify_submission_dir, public_episode_record,
    write_episodes_jsonl, cohorts_for_episodes, pareto_frontier,
)


def _save_traces(path, traces):
    import gzip
    raw = json.dumps(traces, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(path, "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as gz:
            gz.write(raw)


def load_policy(spec):
    if spec in POLICIES:
        return POLICIES[spec]
    p = Path(spec).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Policy not found: {spec} (built-ins: {list(POLICIES)})")
    mod_spec = importlib.util.spec_from_file_location("user_policy", str(p))
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    if hasattr(mod, "make_policy"):
        return mod.make_policy()
    if hasattr(mod, "plan"):
        return mod.plan
    raise AttributeError("Policy file must define plan(obs) or make_policy()")


def cmd_run(a):
    pack = BenchPack(a.pack)
    policy = load_policy(a.policy)
    scenes = pack.scenes if a.scene == "all" else [s.strip() for s in a.scene.split(",") if s.strip()]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    eps, traces = [], {}
    for k in scenes:
        z, calls = run_closed_loop(pack, k, policy, filter_traffic=not a.raw_traffic)
        sc = score_trajectory(pack, k, z)
        eps.append(public_episode_record(k, sc, 0))
        traces[k] = dict(executed=z, previews=[c["preview"] for c in calls])
        print(f"{k}: CLS*={sc['cls']:.2f}, col={sc['col']}, off={sc['off']}, ds={sc['ds']:.2f}m, completed={sc['completed']}")
    write_episodes_jsonl(out / "episodes.jsonl", eps)
    _save_traces(out / "traces.json.gz", traces)
    cohorts = cohorts_for_episodes(eps, pack.manifest["admission"])
    sub = dict(
        schema_version="1.0",
        track=pack.manifest["track"],
        run_id=a.run_id or out.name,
        model=dict(name=a.model_name or a.policy, family=a.model_name or a.policy, kind=a.model_kind),
        config=dict(label=a.model_name or a.policy, protocol_group="v0.2.1_C2_combined", tracker="C2KinematicSmoothTracker",
                    replan_period_s=0.5, horizon_s=20.0, filter_traffic=not a.raw_traffic),
        cost=dict(basis="zero_api_local" if a.model_kind != "llm_api" else "not_applicable", total_usd=0.0, currency="USD"),
        episodes_file="episodes.jsonl",
        traces_file="traces.json.gz",
        source=dict(kind="local_cli_run", notes=a.note or "Generated via `python3 -m tactics_bench run`."),
    )
    sub["cohorts"] = cohorts
    sub["metrics"] = cohorts.get("permitted") or cohorts["all_in_run"]
    (out / "submission.json").write_text(json.dumps(sub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved submission to {out}")


def cmd_score(a):
    v = verify_submission_dir(a.run_dir, pack=BenchPack(a.pack))
    print(json.dumps(dict(run_id=v["run_id"], verification=v["verification"],
                          metrics=v["leaderboard_metrics"], cost=v["cost"]["total_usd"]), ensure_ascii=False, indent=2))


def cmd_leaderboard(a):
    data = build_leaderboard(a.results, a.out, pack=BenchPack(a.pack))
    print(f"Built leaderboard with {len(data['entries'])} entries -> {a.out}")


def cmd_pareto(a):
    pack = BenchPack(a.pack)
    results = Path(a.results)
    points = []
    for d in sorted(results.iterdir()):
        if d.is_dir() and (d / "submission.json").exists():
            v = verify_submission_dir(d, pack=pack)
            if not v["verification"]["leaderboard_eligible"]:
                continue
            m = v["cohorts"].get(a.cohort) or v["leaderboard_metrics"]
            pts = dict(run_id=v["run_id"], name=v["config"].get("short_label") or v["config"].get("label") or v["model"]["name"],
                       cost_usd=float(v["cost"]["total_usd"]), kind=v["model"]["kind"])
            if a.metric in m:
                pts[a.metric] = m[a.metric]
            points.append(pts)
    front, line = pareto_frontier(points, metric_key=a.metric)
    print(json.dumps(dict(frontier_run_ids=[p["run_id"] for p in front], line=line), ensure_ascii=False, indent=2))


def main(argv=None):
    p = argparse.ArgumentParser(prog="tactics_bench", description="Tactics-Drive-Bench public toolkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="Run a Python policy on the 20 s arena")
    r.add_argument("--policy", required=True, help="cv, follow, stop, or path to Python file defining plan(obs)")
    r.add_argument("--scene", default="all", help="all or comma-separated scene ids")
    r.add_argument("--pack", default=None)
    r.add_argument("--out", required=True)
    r.add_argument("--run-id", default=None)
    r.add_argument("--model-name", default=None)
    r.add_argument("--model-kind", default="rule", choices=["rule", "local_llm", "local_nn", "llm_api"])
    r.add_argument("--raw-traffic", action="store_true", help="Use raw unfiltered neighbor history instead of v0.2.1 causal filter")
    r.add_argument("--note", default=None)
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("score", help="Verify a submission directory from traces and episodes")
    s.add_argument("run_dir")
    s.add_argument("--pack", default=None)
    s.set_defaults(func=cmd_score)

    lb = sub.add_parser("build-leaderboard", help="Rebuild leaderboard JSON from results/")
    lb.add_argument("--results", default=str(ROOT / "results"))
    lb.add_argument("--out", default=str(ROOT / "docs" / "data" / "leaderboard.json"))
    lb.add_argument("--pack", default=None)
    lb.set_defaults(func=cmd_leaderboard)

    pf = sub.add_parser("pareto", help="Compute cost-CLS* Pareto frontier")
    pf.add_argument("--results", default=str(ROOT / "results"))
    pf.add_argument("--metric", default="cls")
    pf.add_argument("--cohort", default="permitted")
    pf.add_argument("--pack", default=None)
    pf.set_defaults(func=cmd_pareto)

    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
