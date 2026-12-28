#!/usr/bin/env python3
"""Full public repository verification: pack hashes, trace replay, and leaderboard consistency."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tactics_bench.pack import BenchPack
from tactics_bench.scoring import build_leaderboard


def main():
    pack = BenchPack()
    m = pack.manifest
    n_scenes = len(m["scenes"])
    n_perm = len(pack.eligible_scenes("permitted"))
    assert n_scenes == 30 and n_perm == 30, f"Expected 30 clean scenes in {pack.root}, got {n_scenes}/{n_perm}"

    # 1. File SHA-256 integrity
    for rel, digest in m["files_sha256"].items():
        got = hashlib.sha256((pack.root / rel).read_bytes()).hexdigest()
        assert got == digest, f"SHA-256 mismatch for {rel}"

    # 2. Input / referee isolation: public input files must not leak future ego or future background
    for k in m["scenes"]:
        inp = pack.scene_input(k)
        for forbidden in ("logged", "truth", "background", "background_corners", "logged_corners", "referee", "future_ego"):
            assert forbidden not in inp, f"Forbidden future field {forbidden} in public input {k}"
        assert len(inp["history"]) == 10
        assert len(inp["guide"]) >= 2

    # 3. Verify every submission from previews -> C2 executor -> referee CLS*
    results_dir = ROOT / "results"
    dirs = sorted(d for d in results_dir.iterdir() if d.is_dir() and (d / "submission.json").exists())
    assert dirs, "No submissions found"
    print(f"Verifying {len(dirs)} submissions (full trace replay + referee scoring)...")
    with tempfile.TemporaryDirectory() as td:
        fresh = build_leaderboard(results_dir, Path(td) / "leaderboard.json", pack=pack)
        committed_path = ROOT / "docs" / "data" / "leaderboard.json"
        if committed_path.exists():
            committed = json.loads(committed_path.read_text(encoding="utf-8"))
            # Compare run_ids and their key metrics (ignore ordering/formatting)
            c_map = {e["run_id"]: e["cohorts"] for e in committed["entries"]}
            f_map = {e["run_id"]: e["cohorts"] for e in fresh["entries"]}
            def close(a, b, tol=1e-7):
                if isinstance(a, dict) and isinstance(b, dict):
                    return set(a.keys()) == set(b.keys()) and all(close(a[k], b[k], tol) for k in a)
                if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
                    return abs(float(a) - float(b)) <= tol
                return a == b
            assert close(c_map, f_map), (
                "docs/data/leaderboard.json is out of sync with results/. "
                "Run `python3 -m tactics_bench build-leaderboard` and commit the result."
            )
            print("Committed leaderboard.json matches recomputed cohorts (within 1e-7 tolerance).")
        for e in fresh["entries"]:
            assert e["verification"]["trace_replay_checked"], f"{e['run_id']} lacks trace replay"
            if e["model"]["kind"] == "human_log":
                lm = e["cohorts"]["permitted"]
                assert lm["collision_rate"] == 0.0 and lm["off_corridor_rate"] == 0.0 and lm["completed_rate"] == 1.0, (
                    f"Human Log Reference must be clean on {m['track']}: {lm}"
                )
            print(f"  OK {e['run_id']}: n={e['verification']['scenes_present']} "
                  f"CLS*(permitted)={e['cohorts']['permitted']['cls']:.4f} cost=${e['cost']['total_usd']:.4f}")

    print("ALL PUBLIC PACK VERIFICATION PASSED.")


if __name__ == "__main__":
    main()
