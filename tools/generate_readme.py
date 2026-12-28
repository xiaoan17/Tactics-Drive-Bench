#!/usr/bin/env python3
"""Inject verified leaderboard tables and Pareto summary into README.md."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fmt(v, d=2):
    return "—" if v is None else f"{float(v):.{d}f}"


def main():
    data = json.loads((ROOT / "docs" / "data" / "leaderboard.json").read_text(encoding="utf-8"))
    n_perm = sum(1 for a in data.get("admission", {}).values() if a.get("permitted")) or 30
    entries = [e for e in data["entries"] if e.get("verification", {}).get("leaderboard_eligible")]
    non_ref = [e for e in entries if e["model"]["kind"] != "human_log"]
    non_ref.sort(key=lambda e: e["cohorts"]["permitted"]["cls"], reverse=True)
    log_ref = next((e for e in entries if e["model"]["kind"] == "human_log"), None)

    lines = [
        "| Rank | Model / Configuration | Type | CLS* ↑ | 3s CLS* ↑ | Col. ↓ | Off. ↓ | Completion ↑ | Δs (m) | Jerk ↓ | API Cost ($) |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, e in enumerate(non_ref, 1):
        m = e["cohorts"]["permitted"]
        kind_map = {"llm_api": "Cloud LLM", "local_llm": "Local LLM", "local_nn": "Local NN", "rule": "Rule"}
        kind = kind_map.get(e["model"]["kind"], e["model"]["kind"])
        cost = f"{e['cost']['total_usd']:.3f}" if e["cost"]["total_usd"] > 0 else "0 (local)"
        name = e["config"].get("short_label") or e["config"]["label"] or e["model"]["name"]
        lines.append(
            f"| {i} | {name} | {kind} | {fmt(m['cls'])} | {fmt(m['windows_3s_cls'])} | "
            f"{m['collision_rate']*100:.1f}% | {m['off_corridor_rate']*100:.1f}% | {m['completed_rate']*100:.1f}% | "
            f"{fmt(m['ds'], 1)} | {fmt(m['jerk'])} | {cost} |"
        )
    if log_ref:
        m = log_ref["cohorts"]["permitted"]
        lines.append(
            f"| ref | Human Log Reference (non-competing) | Log | {fmt(m['cls'])} | {fmt(m['windows_3s_cls'])} | "
            f"{m['collision_rate']*100:.1f}% | {m['off_corridor_rate']*100:.1f}% | {m['completed_rate']*100:.1f}% | "
            f"{fmt(m['ds'], 1)} | {fmt(m['jerk'])} | — |"
        )

    # Cloud LLM Pareto points on permitted cohort (cost ascending)
    llms = [e for e in entries if e["model"]["kind"] == "llm_api"]
    for e in llms:
        if "cohort_cost_usd" not in e:
            pass
    llms.sort(key=lambda e: e.get("cohort_cost_usd", {}).get("permitted", e["cost"]["total_usd"]))

    def dominates(a, b):
        ca = a.get("cohort_cost_usd", {}).get("permitted", a["cost"]["total_usd"])
        cb = b.get("cohort_cost_usd", {}).get("permitted", b["cost"]["total_usd"])
        ma = a["cohorts"]["permitted"]["cls"]
        mb = b["cohorts"]["permitted"]["cls"]
        return ca <= cb and ma >= mb and (ca < cb or ma > mb)

    front = [e for e in llms if not any(o is not e and dominates(o, e) for o in llms)]
    front.sort(key=lambda e: e.get("cohort_cost_usd", {}).get("permitted", e["cost"]["total_usd"]))

    plines = [
        f"| Model (short label) | API Model Route | Effort | Formula Cost ({n_perm} scenes, USD) | Gateway-Recorded Cost (USD) | Cost / 1k episodes ($) | Median Latency (s) | CLS* | 3s CLS* | Pareto |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for e in llms:
        c_tot = e.get("cohort_cost_usd", {}).get("permitted", e["cost"]["total_usd"])
        m = e["cohorts"]["permitted"]
        lat = (e.get("latency") or {}).get("median_s")
        is_f = "★" if e in front else ""
        gw = e["cost"].get("gateway_recorded_usd")
        gw_txt = f"${gw:.4f}" if gw is not None else "—"
        plines.append(
            f"| {e['config'].get('short_label', e['model']['name'])} | `{e['model'].get('api_model_id', '')}` | "
            f"{e['config'].get('reasoning_effort') or 'default'} | ${c_tot:.4f} | {gw_txt} | ${c_tot/n_perm*1000:.2f} | "
            f"{fmt(lat, 2)} | {fmt(m['cls'])} | {fmt(m['windows_3s_cls'])} | {is_f} |"
        )

    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    for start, end, body in [
        ("<!-- AUTO:LEADERBOARD:START -->", "<!-- AUTO:LEADERBOARD:END -->", "\n".join(lines)),
        ("<!-- AUTO:PARETO:START -->", "<!-- AUTO:PARETO:END -->", "\n".join(plines)),
    ]:
        assert start in text and end in text, f"Missing markers {start}"
        pre = text.split(start)[0]
        post = text.split(end)[1]
        text = pre + start + "\n" + body + "\n" + end + post
    readme.write_text(text, encoding="utf-8")
    print("README.md auto tables updated.")


if __name__ == "__main__":
    main()
