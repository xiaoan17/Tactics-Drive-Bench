# Hurong-19 Public Task Pack

This directory is the self-contained **input + local referee** package for the 20-second continuous intersection arena (`track = hurong-20s-v0.2.1`).

## Layout

- `manifest.json` — 19 scene IDs, quality-control admission tiers, protocol parameters, provenance, and SHA-256 hashes of every scene file.
- `inputs/<scene>.json` — **public model inputs**: mission portals and target road, vector map regions/movements/topology, continuations, assigned guide reference polyline, and the initial 10 ego history frames at `t = -0.9 .. 0.0 s`. **No future ego or future background trajectories are present here.**
- `referee/<scene>.json.gz` — **local referee data** used by the public scorer for non-reactive background replay and logged reference progress (`Δs_log`). Policies must never read this directory.

## Admission tiers (`manifest.json` → `admission`)

| Cohort key | Rule | Scenes | Purpose |
|---|---|---:|---|
| `all` / `all_in_run` | All development tasks | 19 | Diagnostic completeness |
| `permitted` | `permitted == true` (no initial footprint overlap) | **17** | **Primary leaderboard cohort** |
| `core` | `eligibility == "paired"` (logged trajectory passes 20 s contact-free under both rectangle and original-corner geometry) | **7** | Clean paired-geometry subset |

Blocked start-overlap scenes: `D1_L` (120 overlapping vehicles at start) and `E1_S` (57 overlapping vehicles at start). The admission rule is fixed before comparing models and does not depend on model scores.

## Data provenance & license

Derived from **SWIFTraj Hurong Intersections** (Zenodo DOI [`10.5281/zenodo.18616239`](https://doi.org/10.5281/zenodo.18616239), upstream code [`XinkaiJi/SWIFTraj-Digital-Twin`](https://github.com/XinkaiJi/SWIFTraj-Digital-Twin)) under **CC BY 4.0** metadata license. Derived local-coordinate slices only; no aerial imagery or video is included. See `../../DATA_LICENSE.md`.

Authorized users with the full local build workspace can regenerate this pack deterministically:

```bash
python3 tools/export_public_pack.py --source /path/to/local/Tactics-Drive-Bench
```
