#!/usr/bin/env python3
"""Export the public Hurong-19 task pack from a local authorized Tactics-Drive-Bench workspace.

Requires the user to have obtained SWIFTraj access and generated the local
Tactics-Drive-Bench v0.2.1 directory (inputs, referee, truth, guides, Quality-19).
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path


def write_gz_deterministic(path, obj):
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=6) as gz:
        gz.write(raw)
    path.write_bytes(buf.getvalue())


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="Path to local Tactics-Drive-Bench directory")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "benchmarks" / "hurong-19"))
    a = ap.parse_args()
    src = Path(a.source)
    out = Path(a.out)
    (out / "inputs").mkdir(parents=True, exist_ok=True)
    (out / "referee").mkdir(parents=True, exist_ok=True)

    scenes = json.loads((src / "index.json").read_text())["scenes"]
    guides = json.loads((src / "v0.2.1" / "guides.json").read_text())
    ego_ids = {r["scene"]: str(r["track_id"]) for r in csv.DictReader((src / "results" / "provenance.csv").open())}
    admission = {}
    for r in csv.DictReader((src / "Quality-19" / "results" / "admission.csv").open()):
        admission[r["scene"]] = dict(
            eligibility=r["eligibility"],
            permitted=bool(int(r["permitted"])),
            initial_overlap=r["initial_overlap"] or None,
            original_group=r["original_group"],
            checks=r["checks"].split() if r["checks"] else [],
        )

    files = {}
    for k in scenes:
        m = json.loads((src / "missions" / f"{k}.json").read_text())
        mp = json.loads((src / "maps" / f"{m['map_id']}.json").read_text())
        cont = json.loads((src / "continuations" / f"{m['map_id']}.json").read_text())
        with gzip.open(src / "referee" / f"{k}.json.gz", "rt") as f:
            d = json.load(f)
        truth = json.loads((src / "truth" / f"{k}.json").read_text())
        assert truth[:10] == d["history"]
        meta = guides[k].get("meta", {})
        pub = dict(
            schema_version="1.0",
            track="hurong-20s-v0.2.1",
            id=k,
            ego_id=ego_ids[k],
            mission=m,
            map=mp,
            continuations=cont,
            guide=guides[k]["guide"],
            guide_meta={kk: vv for kk, vv in meta.items() if isinstance(vv, (str, int, float, bool, type(None)))},
            history=d["history"],
        )
        ip = out / "inputs" / f"{k}.json"
        ip.write_text(json.dumps(pub, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
        ref = dict(
            history=d["history"],
            background=d["background"],
            logged=truth[9:],
            history_speed_prev=math.hypot(truth[8][3], truth[8][4]),
        )
        rp = out / "referee" / f"{k}.json.gz"
        write_gz_deterministic(rp, ref)
        files[f"inputs/{k}.json"] = sha256_file(ip)
        files[f"referee/{k}.json.gz"] = sha256_file(rp)

    manifest = dict(
        schema_version="1.0",
        track="hurong-20s-v0.2.1",
        title="Tactics-Drive-Bench · Hurong-19 (20 s continuous intersection arena)",
        scenes=scenes,
        admission=admission,
        cohorts={
            "all": "All 19 development missions (includes 2 missions with initial footprint overlap).",
            "permitted": "17 missions passing the start-overlap admission check (permitted == true). Primary leaderboard cohort.",
            "core": "7 paired missions (eligibility == paired) whose logged ego trajectory completes 20 s contact-free under both geometry checks.",
        },
        corridor_half_width_m=3.5,
        dt_s=0.1,
        horizon_s=20.0,
        replan_period_s=0.5,
        execution_steps=200,
        executor="C2KinematicSmoothTracker(jerk_max=None, longitudinal_max=3.0, lateral_max=4.5, curvature_max=0.23)",
        provenance=dict(
            upstream_dataset="SWIFTraj Hurong Intersections",
            zenodo_doi="10.5281/zenodo.18616239",
            zenodo_record="https://zenodo.org/records/18616239",
            code_repository="https://github.com/XinkaiJi/SWIFTraj-Digital-Twin",
            dataset_license="CC BY 4.0",
            note="Derived local 20 s task slices in local metric coordinates. No aerial raster imagery or video redistributed.",
        ),
        files_sha256=files,
    )
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Exported", len(scenes), "scenes to", out)


if __name__ == "__main__":
    main()
