"""Submission verification, cost computation, cohort aggregation and Pareto frontier."""
import hashlib
import json
import math
from pathlib import Path
from .pack import BenchPack, DEFAULT_PACK


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def compute_cost_usd(usage, pricing):
    """Token-based cost in USD. pricing values are USD per 1,000,000 tokens."""
    pt = int(usage.get("prompt_tokens") or 0)
    ct = int(usage.get("completion_tokens") or 0)
    ca = int(usage.get("cached_tokens") or 0)
    ca = max(0, min(pt, ca))
    pin = float(pricing["input_per_million"])
    pcached = pricing.get("cached_input_per_million")
    pcached = 0.1 * pin if pcached is None else float(pcached)
    pout = float(pricing["output_per_million"])
    return (pt - ca) * pin / 1e6 + ca * pcached / 1e6 + ct * pout / 1e6


EPISODE_METRIC_KEYS = ("cls", "col", "off", "nc", "no", "ds", "jerk", "cmin", "ttc", "speed", "stop")


def summarize_rows(rows):
    if not rows:
        return {}
    n = len(rows)
    out = {k: sum(float(r[k]) for r in rows) / n for k in EPISODE_METRIC_KEYS}
    out["collision_rate"] = out.pop("col")
    out["off_corridor_rate"] = out.pop("off")
    out["collision_free_rate"] = 1.0 - out["collision_rate"]
    out["event_free_rate"] = sum(1.0 for r in rows if not int(r["col"]) and not int(r["off"])) / n
    out["completed_rate"] = sum(int(bool(r.get("completed"))) for r in rows) / n
    out["clean_completed_rate"] = sum(1.0 for r in rows if r.get("completed") and not int(r["col"]) and not int(r["off"])) / n
    out["n"] = n
    if "windows_3s_mean_cls" in rows[0]:
        out["windows_3s_cls"] = sum(float(r["windows_3s_mean_cls"]) for r in rows) / n
    if "cv_fallbacks" in rows[0]:
        out["cv_fallback_episodes"] = sum(1 for r in rows if int(r.get("cv_fallbacks") or 0) > 0)
        out["cv_fallbacks_total"] = sum(int(r.get("cv_fallbacks") or 0) for r in rows)
    return out


def cohorts_for_episodes(episodes, admission):
    groups = {
        "permitted": [e for e in episodes if admission[e["scene"]]["permitted"]],
        "core": [e for e in episodes if admission[e["scene"]]["eligibility"] == "paired"],
        "all_in_run": list(episodes),
    }
    if any("d2p_p95_m" in admission[e["scene"]] for e in episodes):
        mj = [e for e in episodes if float(admission[e["scene"]].get("d2p_p95_m", 999.0)) <= 0.40]
        if mj:
            groups["medium_jitter"] = mj
    if len(episodes) != len([k for k in admission if admission[k]["permitted"]]):
        # also provide all_19 when run covers the full 19
        if len(episodes) == len(admission):
            groups["all_19"] = list(episodes)
    return {k: summarize_rows(v) for k, v in groups.items() if v}


def score_episodes_on_pack(episodes, pack):
    """Recompute CLS* and all safety/comfort fields from stored per-step executed states."""
    from .arena import score_trajectory
    out = []
    for ep in episodes:
        k = ep["scene"]
        z = ep["executed"]
        sc = score_trajectory(pack, k, z)
        sc["scene"] = k
        sc.pop("windows_3s", None)
        if "cv_fallbacks" in ep:
            sc["cv_fallbacks"] = ep["cv_fallbacks"]
        out.append(sc)
    return out


def pareto_frontier(points, metric_key="cls", cost_key="cost_usd"):
    """Non-dominated points maximizing metric and minimizing cost.

    points: list of dicts with finite values for metric_key and cost_key.
    Returns (frontier_points_sorted_by_cost, frontier_line_xy).
    """
    valid = [p for p in points if p.get(metric_key) is not None and p.get(cost_key) is not None
             and math.isfinite(float(p[metric_key])) and math.isfinite(float(p[cost_key]))]
    # Equal cost and equal performance are ties. Keep each method on the
    # frontier, but emit just one vertex per location for the plotted line.
    front = []
    for p in valid:
        c, m = float(p[cost_key]), float(p[metric_key])
        dominated = False
        for q in valid:
            if q is p:
                continue
            qc, qm = float(q[cost_key]), float(q[metric_key])
            if qc <= c + 1e-12 and qm >= m - 1e-12 and (qc < c - 1e-12 or qm > m + 1e-12):
                dominated = True
                break
        if not dominated:
            front.append(p)
    front.sort(key=lambda p: float(p[cost_key]))
    line = []
    for p in front:
        pt = [float(p[cost_key]), float(p[metric_key])]
        if not line or pt != line[-1]:
            line.append(pt)
    return front, line


def competition_frontier(entries, cohort="permitted", metric="cls"):
    """Use verified competitors only. Reference logs have no planning cost."""
    points = []
    for e in entries:
        check = e.get("verification", {})
        if check.get("status") != "verified" or not check.get("leaderboard_eligible"):
            continue
        if e["model"]["kind"] == "human_log":
            continue
        m = e["cohorts"].get(cohort, {})
        cost = e.get("cohort_cost_usd", {}).get(cohort, e["cost"]["total_usd"])
        points.append(dict(run_id=e["run_id"], cost_usd=cost, score=m.get(metric)))
    return pareto_frontier(points, metric_key="score")


def load_episodes_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_episodes_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Store compact public per-episode records (exclude bulky executed arrays by default;
    # caller decides whether to persist executed trajectories separately).
    text = "".join(json.dumps(r, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")


def public_episode_record(scene, scored, cv_fallbacks=0, extra=None):
    keys = ("cls", "col", "off", "nc", "no", "cmin", "ttc", "ds", "logged", "ratio", "acc", "jerk",
            "speed", "stop", "completed", "completed_s", "phase", "windows_3s_mean_cls")
    r = {"scene": scene, **{k: scored[k] for k in keys if k in scored}, "cv_fallbacks": int(cv_fallbacks)}
    if extra:
        r.update(extra)
    return r


def verify_submission_dir(run_dir, pack=None, tol=1e-9):
    """Recompute aggregates and cost from episodes.jsonl + pricing; verify consistency."""
    run_dir = Path(run_dir)
    pack = pack or BenchPack()
    sub = json.loads((run_dir / "submission.json").read_text(encoding="utf-8"))
    eps = load_episodes_jsonl(run_dir / sub.get("episodes_file", "episodes.jsonl"))
    assert len(eps) == len({e["scene"] for e in eps}), f"Duplicate scene in {run_dir}"
    for e in eps:
        assert e["scene"] in pack.manifest["scenes"], f"Unknown scene {e['scene']}"
        # Verify per-scene CLS formula consistency
        expected_cls = 0.0 if (e["col"] or e["off"]) else (
            45.0 * max(0.0, min(1.0, e["ds"] / max(2.0, e["logged"])))
            + 35.0 * max(0.0, min(1.0, e["cmin"] / 1.5))
            + 20.0 * max(0.0, min(1.0, 1.0 - e["jerk"] / 4.1))
        )
        assert abs(e["cls"] - expected_cls) < 1e-9, f"CLS mismatch in {run_dir} scene {e['scene']}"
    recomputed_cohorts = cohorts_for_episodes(eps, pack.manifest["admission"])
    if "cohorts" in sub and sub["cohorts"]:
        for ck, cs in recomputed_cohorts.items():
            if ck in sub["cohorts"]:
                for key in ("cls", "collision_rate", "off_corridor_rate", "jerk", "completed_rate"):
                    if key in sub["cohorts"][ck]:
                        assert abs(sub["cohorts"][ck][key] - cs[key]) < tol, f"Aggregate mismatch {ck}.{key} in {run_dir}"

    cost = sub["cost"]
    basis = cost["basis"]
    if basis == "token_usage_at_pricing":
        c = compute_cost_usd(cost["usage"], cost["pricing"])
        assert abs(c - float(cost["total_usd"])) < max(1e-4, abs(c) * 1e-6), f"Cost mismatch in {run_dir}: {c} vs {cost['total_usd']}"
    elif basis in ("zero_api_local", "rule_based", "not_applicable"):
        assert float(cost["total_usd"]) == 0.0, f"Non-zero cost for {basis} in {run_dir}"

    # Optional gateway cost receipt verification (matched per-request records)
    if cost.get("receipt_file") and (run_dir / cost["receipt_file"]).exists():
        rc = json.loads((run_dir / cost["receipt_file"]).read_text(encoding="utf-8"))
        s_gw = sum(float(x["magpie_cost_usd"]) for x in rc["items"])
        assert abs(s_gw - float(cost["gateway_recorded_usd"])) < 1e-4, f"Gateway cost receipt sum mismatch in {run_dir}"
        assert int(rc["total_requests"]) == int(cost["requests"]), f"Cost receipt request count mismatch in {run_dir}"

    # Optional full trace replay verification: preview -> C2 executor -> referee CLS*
    traces_path = run_dir / sub.get("traces_file", "traces.json.gz")
    trace_check = False
    if traces_path.exists():
        import gzip
        from .arena import track_c2
        from .pack import BenchPack as _BP
        from .metrics import compute_series, rating, mission_progress
        with gzip.open(traces_path, "rt", encoding="utf-8") as f:
            traces = json.load(f)
        ep_by_scene = {e["scene"]: e for e in eps}
        assert set(traces.keys()) == set(ep_by_scene.keys()), f"Trace scenes mismatch in {run_dir}"
        for k, tr in traces.items():
            ref = pack.referee(k)
            if "previews" in tr:
                hist = [list(z) for z in ref["history"]]
                for xy in tr["previews"]:
                    st, _ = track_c2(hist, xy)
                    hist.extend(st)
                exec_states = hist[9:]
            else:
                exec_states = [list(row) for row in tr["executed"]]
            assert len(exec_states) == len(tr["executed"])
            max_diff = max(abs(a - b) for row_a, row_b in zip(exec_states, tr["executed"]) for a, b in zip(row_a, row_b))
            assert max_diff < 1e-6, f"Executor replay mismatch in {run_dir} {k}: {max_diff}"
            bg_scored = ref["background"][9:]
            bg_corners = ref["background_corners"][9:] if "background_corners" in ref else None
            log_corners = ref.get("logged_corners")
            ego_c = None if "previews" in tr else log_corners
            road_union = pack.road_union(k)
            btol = pack.boundary_tolerance_m()
            guide = pack.guide(k)
            series = compute_series(exec_states, bg_scored, guide, 3.5, ref["history_speed_prev"], bg_corners=bg_corners, ego_corners=ego_c, road_union=road_union, boundary_tol=btol)
            log_series = compute_series(ref["logged"], bg_scored, guide, 3.5, ref["history_speed_prev"], bg_corners=bg_corners, ego_corners=log_corners, road_union=road_union, boundary_tol=btol)
            full = rating(series, log_series, 0, 200)
            e = ep_by_scene[k]
            assert abs(full["cls"] - e["cls"]) < 1e-6 and full["col"] == e["col"] and full["off"] == e["off"], (
                f"Referee score mismatch from traces in {run_dir} {k}"
            )
        trace_check = True

    # Input integrity: every scene's public input file hash must match manifest
    manifest_hashes = pack.manifest["files_sha256"]
    for e in eps:
        k = e["scene"]
        assert sha256_bytes((pack.root / "inputs" / f"{k}.json").read_bytes()) == manifest_hashes[f"inputs/{k}.json"]

    # Leaderboard eligibility requires every permitted scene in the chosen pack.
    permitted_ids = {k for k in pack.scenes if pack.manifest["admission"][k]["permitted"]}
    present_ids = {e["scene"] for e in eps}
    eligible = permitted_ids.issubset(present_ids)
    summary_metrics = recomputed_cohorts.get("permitted", recomputed_cohorts["all_in_run"])

    out = dict(sub)
    out["cohorts"] = recomputed_cohorts
    out["verification"] = dict(
        status="verified",
        trace_replay_checked=trace_check,
        scenes_present=len(eps),
        leaderboard_eligible=eligible,
        missing_permitted_scenes=sorted(permitted_ids - present_ids),
        episodes_sha256=sha256_bytes((run_dir / sub.get("episodes_file", "episodes.jsonl")).read_bytes()),
    )
    out["leaderboard_metrics"] = summary_metrics
    return out


def build_leaderboard(results_dir, out_path, pack=None):
    pack = pack or BenchPack()
    results_dir = Path(results_dir)
    entries = []
    for d in sorted(results_dir.iterdir()):
        if not d.is_dir() or not (d / "submission.json").exists():
            continue
        entries.append(verify_submission_dir(d, pack=pack))
    data = dict(
        schema_version="1.0",
        track=pack.manifest["track"],
        title=pack.manifest["title"],
        generated_by="tactics_bench.scoring.build_leaderboard",
        default_cohort="permitted",
        cohorts_meta=pack.manifest["cohorts"],
        admission=pack.manifest["admission"],
        provenance=pack.manifest["provenance"],
        entries=entries,
    )
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Companion JS bundle allows opening docs/index.html directly via file:// offline
    js_path = out_path.with_name("leaderboard.js")
    js_path.write_text("window.TDB_LEADERBOARD = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    # Compact per-scene series for expandable leaderboard rows
    ep_dir = out_path.parent / "episodes"
    ep_dir.mkdir(parents=True, exist_ok=True)
    expected_ep_files = set()
    for entry in entries:
        run_dir = results_dir / entry["run_id"]
        eps = load_episodes_jsonl(run_dir / entry.get("episodes_file", "episodes.jsonl"))
        compact = [{k: e[k] for k in ("scene", "cls", "col", "off", "ds", "jerk", "completed", "completed_s") if k in e} for e in eps]
        entry["episodes_compact"] = compact
        ep_file = ep_dir / f"{entry['run_id']}.json"
        ep_file.write_text(json.dumps(compact, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        expected_ep_files.add(ep_file.name)
    for stale in ep_dir.glob("*.json"):
        if stale.name not in expected_ep_files:
            stale.unlink()
    # Re-write with embedded compact episodes so JSON and JS carry per-scene breakdown
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    js_path.write_text("window.TDB_LEADERBOARD = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    return data
