#!/usr/bin/env python3
"""Pure-Python (zero external dependency) verification gate for benchmarks/hurong-30-v2.

Verifies:
  1. SHA-256 checksums of all inputs/ and referee/ files match manifest.json.
  2. No aerial raster/image/video files exist in the pack (CC BY 4.0 compliance).
  3. inputs/*.json leak no future/referee fields (background, logged, corners).
  4. All 30 scenes pass disjoint ego ID and disjoint time-window checks (>=10 frame gap).
  5. Exact raw 4-corner SAT overlap == 0 across ALL 210 frames (including history!).
  6. Reconstructed ego OBB (from clean corner-derived yaw) vs raw background corners == 0
     across all 200 execution frames.
  7. Heading consistency: |state_yaw - raw_corners_long_axis| mod 180 deg < 0.05 deg
     across ALL vehicles (ego + background) in ALL frames of ALL scenes.
  8. Center consistency: |state_xy - mean(raw_corners)| < 1e-3 m across ALL vehicles.
  9. Mission completion inside [0.5, 19.5] s and guide remaining >= 2.0 m.
 10. History ego states match referee history and referee logged[0] == history[-1].
"""
import argparse
import collections
import gzip
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tactics_bench.geometry import obb_corners, obb_distance, obb_overlap, polyline_metrics, project_polyline
from tactics_bench.metrics import mission_progress


FORBIDDEN_INPUT_KEYS = {"background", "background_corners", "logged", "logged_corners", "truth", "referee"}
FORBIDDEN_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".avi", ".mov", ".tif", ".tiff"}


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def quad_axis_deg(pts):
    e0x = (pts[1][0] - pts[0][0]) + (pts[2][0] - pts[3][0])
    e0y = (pts[1][1] - pts[0][1]) + (pts[2][1] - pts[3][1])
    e1x = (pts[2][0] - pts[1][0]) + (pts[3][0] - pts[0][0])
    e1y = (pts[2][1] - pts[1][1]) + (pts[3][1] - pts[0][1])
    if e0x * e0x + e0y * e0y >= e1x * e1x + e1y * e1y:
        return math.degrees(math.atan2(e0y, e0x))
    return math.degrees(math.atan2(e1y, e1x))


def axis_diff_deg(yaw_rad, axis_deg):
    d = (math.degrees(yaw_rad) - axis_deg + 90.0) % 180.0 - 90.0
    return abs(d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=str(ROOT / "benchmarks" / "hurong-30-v2026.1228"))
    a = ap.parse_args()
    pack_dir = Path(a.pack)
    from tactics_bench.geometry import poly_in_road_union

    # 1. No raster/video assets
    for f in pack_dir.rglob("*"):
        if f.is_file() and f.suffix.lower() in FORBIDDEN_SUFFIXES:
            raise AssertionError(f"Forbidden raster/video asset in public pack: {f}")

    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    scenes = manifest["scenes"]
    hashes = manifest["files_sha256"]
    assert len(scenes) == len(set(scenes)), "Duplicate scene IDs in manifest"

    windows_by_site = collections.defaultdict(list)
    egos_by_site = collections.defaultdict(set)
    maneuvers = collections.Counter()
    sites = collections.Counter()
    max_hdg_err = 0.0
    max_ctr_err = 0.0
    min_raw_clr_all = 1e9
    min_init_clr_all = 1e9
    total_vehicle_frames = 0
    total_raw_hits = 0
    total_obb_hits = 0
    total_road_off = 0
    birth_flips = 0
    midtrack_flips = 0
    midtrack_flips_near50 = 0
    road_cache = {}

    for sid in scenes:
        ip = pack_dir / "inputs" / f"{sid}.json"
        rp = pack_dir / "referee" / f"{sid}.json.gz"
        ib = ip.read_bytes()
        rb = rp.read_bytes()
        assert sha256_bytes(ib) == hashes[f"inputs/{sid}.json"], f"SHA mismatch input {sid}"
        assert sha256_bytes(rb) == hashes[f"referee/{sid}.json.gz"], f"SHA mismatch referee {sid}"

        inp = json.loads(ib.decode("utf-8"))
        bad_keys = FORBIDDEN_INPUT_KEYS & set(inp.keys())
        assert not bad_keys, f"Forbidden future keys in {ip}: {bad_keys}"

        with gzip.open(rp, "rt", encoding="utf-8") as f:
            ref = json.load(f)

        adm = manifest["admission"][sid]
        site = adm["site"]
        if site not in road_cache:
            rbp = pack_dir / "road_boundaries" / f"{site}.json"
            rb_bytes = rbp.read_bytes()
            assert sha256_bytes(rb_bytes) == hashes[f"road_boundaries/{site}.json"], f"SHA mismatch road_boundaries {site}"
            road_cache[site] = json.loads(rb_bytes.decode("utf-8"))["polygons"]
        road_union = road_cache[site]
        tol = float(manifest.get("boundary_tolerance_m", 0.05))
        ego_id = inp["ego_id"]
        first_f, last_f = adm["first_frame"], adm["last_frame"]
        assert last_f - first_f == 209, f"Expected 210 frames in {sid}"
        assert ego_id not in egos_by_site[site], f"Duplicate ego {ego_id} on site {site}"
        for a0, b0, prev_sid in windows_by_site[site]:
            assert last_f + 10 < a0 or first_f - 10 > b0, f"Overlapping windows on {site}: {sid} vs {prev_sid}"
        egos_by_site[site].add(ego_id)
        windows_by_site[site].append((first_f, last_f, sid))
        maneuvers[adm["maneuver"]] += 1
        sites[site] += 1

        # History/logged consistency
        assert inp["history"] == ref["history"]
        assert len(ref["history"]) == 10 and len(ref["logged"]) == 201
        assert len(ref["background"]) == 210 and len(ref["background_corners"]) == 210
        assert ref["history"][-1] == ref["logged"][0]
        assert ref["history_corners"][-1] == ref["logged_corners"][0]

        # Build full 210 ego states/corners
        ego_states_210 = ref["history"][:9] + ref["logged"]
        ego_corners_210 = ref["history_corners"][:9] + ref["logged_corners"]
        assert len(ego_states_210) == 210 and len(ego_corners_210) == 210

        # Check mission completion & guide end margin
        prog = mission_progress(ref["logged"], inp["mission"])
        assert prog["completed_s"] is not None and 0.5 <= prog["completed_s"] <= 19.5, f"Mission incomplete in {sid}: {prog}"
        guide = inp["guide"]
        s_list, tot_s = polyline_metrics(guide)
        end_s, _ = project_polyline(ref["logged"][-1][0], ref["logged"][-1][1], guide, s_list)
        assert tot_s - end_s >= 2.0, f"Guide ends too close in {sid}: rem={tot_s - end_s:.2f}m"

        # Per-frame checks across all 210 frames
        min_clr_scene = 1e9
        init_clr_scene = 1e9
        prev_bg = {}
        seen_streak = {}
        for j in range(210):
            eg = ego_states_210[j]
            ec = ego_corners_210[j]
            assert ego_id not in ref["background"][j], f"Ego leaked into bg in {sid} frame {j}"
            if j >= 9:
                if not poly_in_road_union(ec, road_union, tol=tol):
                    total_road_off += 1
                    raise AssertionError(f"Logged ego outside road_union in {sid} frame {j}!")
            # Ego heading & center consistency
            total_vehicle_frames += 1
            he = axis_diff_deg(eg[2], quad_axis_deg(ec))
            cx = sum(p[0] for p in ec) / 4.0
            cy = sum(p[1] for p in ec) / 4.0
            ce = math.hypot(eg[0] - cx, eg[1] - cy)
            if he > max_hdg_err: max_hdg_err = he
            if ce > max_ctr_err: max_ctr_err = ce
            assert he < 0.05, f"Ego heading mismatch {sid}@{j}: {he:.3f}°"
            assert ce < 1e-3, f"Ego center mismatch {sid}@{j}: {ce:.5f}m"

            ec_obb = obb_corners(eg[0], eg[1], eg[2], eg[5], eg[6]) if j >= 10 else None
            new_streak = {}
            for vid, b in ref["background"][j].items():
                bc = ref["background_corners"][j][vid]
                streak = seen_streak.get(vid, 0) + 1
                new_streak[vid] = streak
                if vid in prev_bg:
                    dy = abs(math.degrees(math.atan2(math.sin(b[2] - prev_bg[vid][2]), math.cos(b[2] - prev_bg[vid][2]))))
                    if dy > 90.0:
                        if streak == 2:
                            birth_flips += 1
                        else:
                            midtrack_flips += 1
                            if math.hypot(b[0] - eg[0], b[1] - eg[1]) <= 50.0:
                                midtrack_flips_near50 += 1
                total_vehicle_frames += 1
                he_b = axis_diff_deg(b[2], quad_axis_deg(bc))
                cxb = sum(p[0] for p in bc) / 4.0
                cyb = sum(p[1] for p in bc) / 4.0
                ceb = math.hypot(b[0] - cxb, b[1] - cyb)
                if he_b > max_hdg_err: max_hdg_err = he_b
                if ceb > max_ctr_err: max_ctr_err = ceb
                assert he_b < 0.05, f"BG heading mismatch {sid} vid={vid}@{j}: {he_b:.3f}°"
                assert ceb < 1e-3, f"BG center mismatch {sid} vid={vid}@{j}: {ceb:.5f}m"

                if math.hypot(b[0] - eg[0], b[1] - eg[1]) > 20.0:
                    continue
                if obb_overlap(ec, bc):
                    total_raw_hits += 1
                    raise AssertionError(f"RAW POLYGON OVERLAP in {sid} frame {j} vid={vid}!")
                if ec_obb is not None and obb_overlap(ec_obb, bc):
                    total_obb_hits += 1
                    raise AssertionError(f"OBB EGO OVERLAP in {sid} frame {j} vid={vid}!")
                if j >= 9:
                    d = obb_distance(ec, bc)
                    if d < min_clr_scene: min_clr_scene = d
                    if j == 9 and d < init_clr_scene: init_clr_scene = d
            prev_bg = ref["background"][j]
            seen_streak = new_streak
        min_raw_clr_all = min(min_raw_clr_all, min_clr_scene)
        min_init_clr_all = min(min_init_clr_all, init_clr_scene)
        assert init_clr_scene >= 0.30, f"Low init clearance in {sid}: {init_clr_scene:.3f}m"
        assert min_clr_scene >= 0.15, f"Low min clearance in {sid}: {min_clr_scene:.3f}m"

    print(f"PASS: {len(scenes)} scenes verified in {pack_dir}")
    print(f"  sites:              {dict(sorted(sites.items()))}")
    print(f"  maneuvers:          {dict(sorted(maneuvers.items()))}")
    print(f"  vehicle-frames:     {total_vehicle_frames:,}")
    print(f"  max |yaw - axis|:   {max_hdg_err:.6f} deg (limit 0.05 deg)")
    print(f"  max |xy - ctr|:     {max_ctr_err:.6f} m   (limit 0.001 m)")
    print(f"  raw polygon hits:   {total_raw_hits}")
    print(f"  reconstructed hits: {total_obb_hits}")
    print(f"  road off frames:    {total_road_off}")
    print(f"  bg birth flips:     {birth_flips} (streak==2, strictly causal)")
    print(f"  bg midtrack flips:  {midtrack_flips} (within 50m ego: {midtrack_flips_near50})")
    print(f"  min init clearance: {min_init_clr_all:.3f} m")
    print(f"  min exec clearance: {min_raw_clr_all:.3f} m")


if __name__ == "__main__":
    main()
