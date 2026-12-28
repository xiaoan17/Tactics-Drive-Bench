#!/usr/bin/env python3
"""Attach exact per-cohort API cost to LLM submissions from per-scene token usage."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tactics_bench.pack import BenchPack
from tactics_bench.scoring import compute_cost_usd


def main():
    pack = BenchPack()
    for d in sorted((ROOT / "results").iterdir()):
        sub_p = d / "submission.json"
        if not sub_p.exists():
            continue
        sub = json.loads(sub_p.read_text(encoding="utf-8"))
        if sub["cost"]["basis"] != "token_usage_at_pricing":
            continue
        sdir = ROOT / "runs_local" / d.name / "scenes"
        if not sdir.exists():
            continue
        pricing = sub["cost"]["pricing"]
        by_scene = {}
        for f in sdir.glob("*.json"):
            o = json.loads(f.read_text())
            u = dict(prompt_tokens=0, cached_tokens=0, completion_tokens=0, reasoning_tokens=0)
            for c in o["calls_audit"]:
                for k in u:
                    u[k] += int(c["usage"].get(k) or 0)
            by_scene[o["scene"]] = u
        c_permitted = sum(compute_cost_usd(u, pricing) for k, u in by_scene.items() if pack.manifest["admission"][k]["permitted"])
        c_core = sum(compute_cost_usd(u, pricing) for k, u in by_scene.items() if pack.manifest["admission"][k]["eligibility"] == "paired")
        sub["cohort_cost_usd"] = {"permitted": round(c_permitted, 6), "core": round(c_core, 6)}
        sub["cost"]["cost_per_1000_episodes_usd"] = round(c_permitted / max(1, len([k for k in by_scene if pack.manifest["admission"][k]["permitted"]])) * 1000, 4)
        sub_p.write_text(json.dumps(sub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(d.name, sub["cohort_cost_usd"])


if __name__ == "__main__":
    main()
