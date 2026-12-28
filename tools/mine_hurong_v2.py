#!/usr/bin/env python3
"""Mine and export clean, geometry-consistent 20 s intersection missions (hurong-v2).

Runs on the authorized SWIFTraj host (requires pyarrow, numpy, shapely, scipy).
Zero planner outputs are read. Never overwrites hurong-19 / v0.2.1.

Key fixes over hurong-19 (v0.2.1):
  1. Preserves raw SWIFTraj 4-corner polygons (ground_corners) in referee/ for exact
     SAT polygon collision and clearance checks (eliminates phantom sideways hits).
  2. Derives vehicle yaw from the ground_corners long axis with causal sign latching
     (never overwrites yaw with atan2(vy, vx) at noisy low speeds).
  3. Checks ego footprint containment against real F1-annotated drivable road regions
     instead of an arbitrary +/-3.5 m buffer around the guide line.
  4. Enforces zero raw-polygon overlap on all 210 frames (including newly appeared
     frame-0 vehicles), complete mission completion inside [0.5, 19.5] s, guide
     coverage past t=20 s, and center/corner consistency.
"""
import argparse
import collections
import gzip
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import shapely as sh
from shapely.geometry import LineString, Point, Polygon


SITES = ("C4", "D1", "D2", "E1", "E2", "E3")
# Existing annotated entry gates (from maps.py, in F1 local metres before registration matrix M)
# Kept identical to Tactics-Drive-Bench v0.1 so portals are reproducible without hand-tuning.
STARTS_F1 = {
    "C4": {"3": [[-192.1, 41], [-186, 41]], "5": [[-157, 9.4], [-157, 16.5]], "1": [[-218, 0.1], [-218, 7.8]]},
    "D1": {"9": [[110, -6.4], [110, 2.2]], "6": [[176, 2.35], [176, 9.6]], "2": [[318, 4.1], [318, 12.6]]},
    "D2": {"13": [[218.4, 25], [239.1, 25]], "4": [[373, 8.8], [373, 15.5]], "8": [[464, 0.6], [464, 7.3]]},
    "E1": {"1": [[-325, -9.1], [-325, 0.2]], "3": [[-267, -3.75], [-267, 3.2]]},
    "E2": {"1": [[-221, -15.8], [-221, -3.2]], "6": [[-189.3, -42], [-182.8, -42]]},
    "E3": {"5": [[-169, -4], [-169, 10.7]]},
}


def wrap_angle(a):
    return math.atan2(math.sin(a), math.cos(a))


def unit_vec(v):
    n = float(np.linalg.norm(v))
    return v / max(n, 1e-9)


def write_gz_deterministic(path, obj, compresslevel=9):
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=compresslevel) as gz:
        gz.write(raw)
    Path(path).write_bytes(buf.getvalue())


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def obb_corners_np(x, y, heading, length, width):
    c, s = math.cos(heading), math.sin(heading)
    fx, fy = c * 0.5 * length, s * 0.5 * length
    nx, ny = -s * 0.5 * width, c * 0.5 * width
    return np.array([
        [x + fx + nx, y + fy + ny],
        [x - fx + nx, y - fy + ny],
        [x - fx - nx, y - fy - ny],
        [x + fx - nx, y + fy - ny],
    ], dtype=float)


def quad_axis_angle(pts):
    """Exact rectangle long-axis orientation mod pi from 4 ordered polygon vertices."""
    # Opposite edge pairs: (0->1, 3->2) and (1->2, 0->3)
    e0 = (pts[1] - pts[0]) + (pts[2] - pts[3])
    e1 = (pts[2] - pts[1]) + (pts[3] - pts[0])
    v = e0 if (e0[0] * e0[0] + e0[1] * e0[1]) >= (e1[0] * e1[0] + e1[1] * e1[1]) else e1
    ang = math.atan2(float(v[1]), float(v[0]))
    # Canonicalize to (-pi/2, pi/2]
    if ang <= -0.5 * math.pi:
        ang += math.pi
    elif ang > 0.5 * math.pi:
        ang -= math.pi
    return ang


def align_axis_to_ref(axis_ang, ref_ang):
    """Choose axis_ang or axis_ang+pi closest to ref_ang."""
    d0 = abs(wrap_angle(axis_ang - ref_ang))
    d1 = abs(wrap_angle(axis_ang + math.pi - ref_ang))
    return wrap_angle(axis_ang if d0 <= d1 else axis_ang + math.pi)


def sat_overlap_quads(c1, c2, tol=1e-9):
    """Fast pure-numpy SAT overlap test for two 4x2 convex quadrilaterals."""
    for poly in (c1, c2):
        for i in range(4):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % 4]
            nx, ny = -(by - ay), bx - ax
            n = math.hypot(nx, ny)
            if n < 1e-15:
                continue
            nx /= n
            ny /= n
            p1 = c1[:, 0] * nx + c1[:, 1] * ny
            p2 = c2[:, 0] * nx + c2[:, 1] * ny
            if p1.min() > p2.max() + tol or p2.min() > p1.max() + tol:
                return False
    return True


def quad_min_dist(c1, c2):
    if sat_overlap_quads(c1, c2):
        return 0.0
    return float(Polygon(c1).distance(Polygon(c2)))


def forward_cross(a, b, portal):
    x, y = portal["segment"][0]
    wx = portal["segment"][1][0] - x
    wy = portal["segment"][1][1] - y
    nx, ny = portal["normal"]
    s = (a[0] - x) * nx + (a[1] - y) * ny
    vx, vy = b[0] - a[0], b[1] - a[1]
    v = vx * nx + vy * ny
    if not (v > 1e-6 and -v <= s < 0.0):
        return False
    qx = (a[0] - (s / v) * vx) - x
    qy = (a[1] - (s / v) * vy) - y
    f = (qx * wx + qy * wy) / (wx * wx + wy * wy)
    return 0.0 <= f <= 1.0


def mission_progress(xy, mission):
    entry = exit_at = finish = None
    err = None
    end = mission["goal"]
    nx, ny = end["normal"]
    for j in range(1, len(xy)):
        a, b = xy[j - 1], xy[j]
        if entry is None:
            if forward_cross(a, b, mission["entry"]):
                entry = j
            continue
        if exit_at is None and forward_cross(a, b, end):
            ref = xy[max(j - 5, 0)]
            vx, vy = b[0] - ref[0], b[1] - ref[1]
            e = abs(wrap_angle(math.atan2(vy, vx) - end["heading_rad"]))
            if math.hypot(vx, vy) > 0.15 and e <= math.pi / 4.0:
                exit_at = j
                err = math.degrees(e)
        if exit_at is not None:
            dist = (b[0] - end["center"][0]) * nx + (b[1] - end["center"][1]) * ny
            if dist < -0.1:
                exit_at = None
                err = None
            elif dist >= 1.0:
                finish = j
                break
    phase = "complete" if finish is not None else ("leaving" if exit_at is not None else ("crossing" if entry is not None else "approach"))
    return dict(
        phase=phase,
        entry_s=None if entry is None else entry / 10.0,
        exit_s=None if exit_at is None else exit_at / 10.0,
        completed_s=None if finish is None else finish / 10.0,
        heading_error_deg=err,
    )


def make_entry_gate(site, road_id, movement, reg_matrix):
    M = np.asarray(reg_matrix, float)
    ap = np.asarray(STARTS_F1[site][road_id], float) @ M[:2] + M[2]
    xy = np.asarray(movement["center"], float)
    i = movement["entry_index"]
    ref = unit_vec(xy[i] - xy[max(0, i - 9)])
    a, b = ap[0], ap[1]
    t = unit_vec(b - a)
    n = np.array([-t[1], t[0]])
    if float(np.dot(ref, n)) < 0:
        n = -n
    if float(np.dot(ref, n)) <= 0.24:
        return None
    return dict(
        segment=np.round([a, b], 4).tolist(),
        center=np.round((a + b) / 2.0, 4).tolist(),
        normal=np.round(n, 4).tolist(),
        heading_rad=round(math.atan2(float(ref[1]), float(ref[0])), 6),
        span_m=round(float(np.linalg.norm(b - a)), 3),
        source="F1 annotated approach",
    )


def build_site_routes(site, mp):
    routes = {}
    M = mp["registration"]
    for route_id, mv in sorted(mp["movements"].items()):
        roads = mv["roads"]
        if len(roads) != 3 or mv["support"] < 3 or not mv.get("simple", True):
            continue
        start_r, _, goal_r = roads
        if start_r not in STARTS_F1.get(site, {}) or goal_r not in mp["portals"]:
            continue
        entry = make_entry_gate(site, start_r, mv, M)
        if entry is None:
            continue
        routes[route_id] = dict(
            route_id=route_id,
            roads=roads,
            maneuver=mv["maneuver"],
            support=int(mv["support"]),
            grade=mv.get("quality", "multi"),
            entry=entry,
            goal=mp["portals"][goal_r],
            goal_road_id=goal_r,
            junction_id=roads[1],
        )
    return routes


def build_road_union(mp):
    polys = []
    for r in mp["regions"]:
        p = Polygon(r["xy"])
        if not p.is_valid:
            p = p.buffer(0)
        polys.append(p)
    raw_u = sh.union_all(polys).buffer(0.0)
    # Close internal raster-border gaps (~1-2 m painted divider lines between road/junction polygons)
    # without materially expanding exterior road boundaries.
    closed = raw_u.buffer(1.2).buffer(-1.2)
    return raw_u, closed


def load_site_f2(raw_dir, site, x_sign):
    """Load all valid non-imputed F2 observations indexed by frame and by vehicle_id."""
    p = Path(raw_dir) / f"Hurong_20220617_{site}_F2.zip"
    with zipfile.ZipFile(p) as z:
        meta = json.loads(z.read(next(n for n in z.namelist() if n.endswith(".json"))))
        cols = [
            "vehicle_id", "vehicle_class", "vehicle_length", "vehicle_width",
            "frame_index", "lane_id", "ground_x", "ground_y", "ground_corners", "is_imputed",
        ]
        data = pq.read_table(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith(".parquet")))), columns=cols, use_threads=False)
    md5_h = hashlib.md5()
    with p.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            md5_h.update(blk)

    by_frame = collections.defaultdict(dict)  # frame -> {vid: (cx, cy, gxy_diff, corners_4x2, L, W, lane, axis)}
    tracks = {}  # vid -> dict(cls, L, W, frames_map)
    for row in range(data.num_rows):
        vid = int(data["vehicle_id"][row].as_py())
        vcls = data["vehicle_class"][row].as_py()
        L = float(data["vehicle_length"][row].as_py())
        W = float(data["vehicle_width"][row].as_py())
        if L <= 0 or W <= 0:
            continue
        ts = data["frame_index"][row].values.to_numpy(zero_copy_only=False)
        xs = data["ground_x"][row].values.to_numpy(zero_copy_only=False)
        ys = data["ground_y"][row].values.to_numpy(zero_copy_only=False)
        lanes = data["lane_id"][row].values.to_numpy(zero_copy_only=False)
        imp = data["is_imputed"][row].values.to_numpy(zero_copy_only=False)
        cvals = data["ground_corners"][row].values
        valid_idx = np.flatnonzero((imp == 0) & np.isfinite(xs) & np.isfinite(ys))
        if not len(valid_idx):
            continue
        vid_s = str(vid)
        fmap = {}
        for q in valid_idx:
            t = int(ts[q])
            pts = np.asarray(cvals[int(q)].as_py(), dtype=float).reshape(4, 2)
            if not np.isfinite(pts).all():
                continue
            # Apply exact site x_sign mirroring matching maps/<site>.json
            pts[:, 0] *= x_sign
            gx = float(xs[q]) * x_sign
            gy = float(ys[q])
            cx = float(pts[:, 0].mean())
            cy = float(pts[:, 1].mean())
            gdiff = math.hypot(gx - cx, gy - cy)
            lane = int(lanes[q]) if np.isfinite(lanes[q]) else -1
            axis = quad_axis_angle(pts)
            rec = (cx, cy, gdiff, pts, L, W, lane, axis)
            # Guard rare duplicate frame entries
            if t not in by_frame or vid_s not in by_frame[t]:
                by_frame[t][vid_s] = rec
                fmap[t] = rec
        tracks[vid_s] = dict(cls=vcls, L=L, W=W, fmap=fmap)
    return meta, md5_h.hexdigest(), by_frame, tracks


def build_causal_track_states(vid_fmap, frames_list, fallback_yaw=None):
    """Build strictly causal 7D states [cx, cy, yaw, vx, vy, L, W] from corner centroids + long axis.

    Never reads future frames! Velocity uses causal backward diff over <=3 frames (0.3 s).
    Yaw uses exact ground_corners long axis; sign (0 vs pi) latches at speed >= 0.8 m/s and
    only flips ~180 deg after sustained opposite motion (>=5 consecutive frames at >=1.5 m/s
    with >=1.5 m cumulative opposite displacement), eliminating noisy mid-track 180 deg flips.
    """
    out = []
    hist_pts = collections.deque(maxlen=4)  # (t, cx, cy)
    last_t = None
    last_yaw = None
    last_xy = None
    has_motion_sign = False
    opp_streak = 0
    opp_disp = 0.0
    for t in frames_list:
        rec = vid_fmap.get(t)
        if rec is None:
            hist_pts.clear()
            last_t = None
            last_yaw = None
            last_xy = None
            has_motion_sign = False
            opp_streak = 0
            opp_disp = 0.0
            out.append(None)
            continue
        cx, cy, _, pts, L, W, _, axis = rec
        if last_t is not None and t != last_t + 1:
            hist_pts.clear()
            last_yaw = None
            last_xy = None
            has_motion_sign = False
            opp_streak = 0
            opp_disp = 0.0
        step_dx = 0.0 if last_xy is None else (cx - last_xy[0])
        step_dy = 0.0 if last_xy is None else (cy - last_xy[1])
        hist_pts.append((t, cx, cy))
        if len(hist_pts) >= 2:
            t0, x0, y0 = hist_pts[0]
            dt = (t - t0) / 10.0
            vx, vy = (cx - x0) / dt, (cy - y0) / dt
        else:
            vx, vy = 0.0, 0.0
        sp = math.hypot(vx, vy)
        if not has_motion_sign:
            if sp >= 0.8 and len(hist_pts) >= 2:
                yaw = align_axis_to_ref(axis, math.atan2(vy, vx))
                has_motion_sign = True
                opp_streak = 0
                opp_disp = 0.0
            elif last_yaw is not None:
                yaw = align_axis_to_ref(axis, last_yaw)
            elif fallback_yaw is not None:
                yaw = align_axis_to_ref(axis, fallback_yaw)
            else:
                yaw = axis
        else:
            yaw = align_axis_to_ref(axis, last_yaw)
            if sp >= 1.5:
                proj = vx * math.cos(yaw) + vy * math.sin(yaw)
                step_proj = step_dx * math.cos(yaw) + step_dy * math.sin(yaw)
                if proj < -0.5 * sp:
                    opp_streak += 1
                    opp_disp += max(0.0, -step_proj)
                    if opp_streak >= 5 and opp_disp >= 1.5:
                        yaw = wrap_angle(yaw + math.pi)
                        opp_streak = 0
                        opp_disp = 0.0
                else:
                    opp_streak = 0
                    opp_disp = 0.0
            else:
                opp_streak = 0
                opp_disp = 0.0
        last_t = t
        last_yaw = yaw
        last_xy = (cx, cy)
        out.append([round(cx, 5), round(cy, 5), round(yaw, 6), round(vx, 5), round(vy, 5), round(L, 4), round(W, 4)])
    return out


def gaussian_smooth_1d(arr, sigma=1.5):
    r = max(1, int(math.ceil(3 * sigma)))
    xs = np.arange(-r, r + 1, dtype=float)
    w = np.exp(-0.5 * (xs / sigma) ** 2)
    w /= w.sum()
    padded = np.pad(arr, r, mode="edge")
    return np.convolve(padded, w, mode="valid")


def mine_site(raw_dir, maps_dir, cont_dir, site, max_per_route=40):
    mp = json.loads((Path(maps_dir) / f"{site}.json").read_text())
    cont = json.loads((Path(cont_dir) / f"{site}.json").read_text())
    x_sign = int(mp["x_sign"])
    routes = build_site_routes(site, mp)
    raw_road_union, road_union = build_road_union(mp)
    road_ctr_buf = road_union.buffer(0.25)
    road_cnr_buf = road_union.buffer(0.80)
    sh.prepare(road_union)
    sh.prepare(road_ctr_buf)
    sh.prepare(road_cnr_buf)
    sh.prepare(raw_road_union)
    print(f"[{site}] loading F2 (x_sign={x_sign:+d}), {len(routes)} ready routes: {list(routes.keys())}", flush=True)
    meta, md5, by_frame, tracks = load_site_f2(raw_dir, site, x_sign)
    print(f"[{site}] loaded {len(tracks)} vehicles, {len(by_frame)} frames", flush=True)

    guides = {}
    guide_lens = {}
    for rid in routes:
        pts = list(mp["movements"][rid]["center"]) + list(cont.get(rid, []))
        guides[rid] = LineString(pts)
        guide_lens[rid] = guides[rid].length

    # Mine candidate 210-frame crossings per route
    candidates = []
    stats = collections.Counter()
    for vid_s, tr in tracks.items():
        if tr["cls"] != "Car":
            continue
        if not (3.3 <= tr["L"] <= 6.2 and 1.5 <= tr["W"] <= 3.0):
            continue
        fmap = tr["fmap"]
        ts = sorted(fmap.keys())
        if len(ts) < 210:
            continue
        # Partition into continuous non-imputed segments of length >= 210
        segs = []
        s0 = 0
        for i in range(1, len(ts)):
            if ts[i] != ts[i - 1] + 1:
                if i - s0 >= 210:
                    segs.append((ts[s0], ts[i - 1]))
                s0 = i
        if len(ts) - s0 >= 210:
            segs.append((ts[s0], ts[-1]))

        for t_lo, t_hi in segs:
            # Find contiguous road sequence transitions containing junction 50/51
            seg_ts = range(t_lo, t_hi + 1)
            lanes = [fmap[t][6] for t in seg_ts]
            runs = []
            r0 = 0
            for i in range(1, len(lanes)):
                if lanes[i] != lanes[r0]:
                    runs.append((lanes[r0], t_lo + r0, t_lo + i - 1))
                    r0 = i
            runs.append((lanes[r0], t_lo + r0, t_hi))
            for ri in range(1, len(runs) - 1):
                r_in, _, in_end = runs[ri - 1]
                r_j, j_start, j_end = runs[ri]
                r_out, out_start, _ = runs[ri + 1]
                if r_j not in (50, 51):
                    continue
                route_id = f"{r_in}-{r_j}-{r_out}"
                if route_id not in routes:
                    continue
                stats["route_hits"] += 1
                rt = routes[route_id]
                # Center window around junction entry: start 3-6 s before entry, require full 210 frames inside segment
                mid_entry = in_end
                # Pick deterministic start_frame ~ 4.5 s before entry (clamped to valid segment bounds)
                cand_starts = [mid_entry - 45, mid_entry - 35, mid_entry - 55, mid_entry - 25, mid_entry - 65]
                chosen_start = None
                for st in cand_starts:
                    first_f = st - 9
                    last_f = st + 200
                    if first_f < t_lo or last_f > t_hi:
                        continue
                    # Quick pre-check: ego completes mission inside [0.5, 19.5] s
                    xy_w = [(fmap[t][0], fmap[t][1]) for t in range(st, last_f + 1)]
                    prog = mission_progress(xy_w, rt)
                    if prog["completed_s"] is None or not (0.5 <= prog["completed_s"] <= 19.5):
                        continue
                    if prog["entry_s"] is None or prog["entry_s"] < 0.2:
                        continue
                    chosen_start = (st, prog)
                    break
                if chosen_start is None:
                    stats["fail_window_or_progress"] += 1
                    continue

                st, prog = chosen_start
                first_f, last_f = st - 9, st + 200
                frames_210 = list(range(first_f, last_f + 1))

                # Gate A: center vs corner consistency + max step
                max_gdiff = max(fmap[t][2] for t in frames_210)
                if max_gdiff > 1.00:
                    stats["fail_center_diff"] += 1
                    continue
                pts_210 = [fmap[t][3] for t in frames_210]
                xy_210 = np.array([[fmap[t][0], fmap[t][1]] for t in frames_210], dtype=float)
                steps = np.linalg.norm(np.diff(xy_210, axis=0), axis=1)
                if float(steps.max()) > 2.8:
                    stats["fail_step_jump"] += 1
                    continue
                # Guide coverage check (no beyond_exit!)
                gline = guides[route_id]
                glen = guide_lens[route_id]
                end_s = gline.project(Point(xy_210[-1]))
                if end_s >= glen - 2.0:
                    stats["fail_guide_end"] += 1
                    continue
                # Quick check: max guide offset along trajectory
                g_dists = [gline.distance(Point(p)) for p in xy_210[9::5]]
                max_guide_off = float(max(g_dists))

                # Gate B: real annotated road boundary containment on ALL 201 scored frames.
                # Center must stay inside seam-closed road union (+0.25 m simplify tol);
                # raw 4-corners (wide SWIFTraj bboxes) must stay within +0.80 m of closed union.
                pts_ctr = sh.points(xy_210[9:])
                if not bool(np.all(sh.covers(road_ctr_buf, pts_ctr))):
                    stats["fail_road_center"] += 1
                    continue
                all_cnr = np.vstack(pts_210[9:])
                pts_cnr = sh.points(all_cnr)
                if not bool(np.all(sh.covers(road_cnr_buf, pts_cnr))):
                    stats["fail_road_corner"] += 1
                    continue
                out_mask_ctr = ~sh.covers(road_union, pts_ctr)
                max_ctr_out = float(sh.distance(road_union, pts_ctr[out_mask_ctr]).max()) if out_mask_ctr.any() else 0.0
                out_mask_cnr = ~sh.covers(road_union, pts_cnr)
                max_road_out = float(sh.distance(road_union, pts_cnr[out_mask_cnr]).max()) if out_mask_cnr.any() else 0.0
                strict_road_ok = (max_ctr_out == 0.0 and max_road_out == 0.0)

                # Gate C: ZERO raw polygon overlap across ALL 210 frames (including t=-0.9..0.0 and frame-0 newborns!)
                min_clear_exec = 50.0
                init_clear = 50.0
                near50_t0 = 0
                unique_near50 = set()
                raw_hit = False
                for j, t in enumerate(frames_210):
                    ec = pts_210[j]
                    ex, ey = xy_210[j]
                    frame = by_frame[t]
                    for oid, orec in frame.items():
                        if oid == vid_s:
                            continue
                        dx = orec[0] - ex
                        dy = orec[1] - ey
                        dist = math.hypot(dx, dy)
                        if dist <= 50.0:
                            unique_near50.add(oid)
                            if j == 9:
                                near50_t0 += 1
                        if dist > 20.0:
                            continue
                        bc = orec[3]
                        if sat_overlap_quads(ec, bc):
                            raw_hit = True
                            break
                        if j >= 9:
                            d = quad_min_dist(ec, bc)
                            if d < min_clear_exec:
                                min_clear_exec = d
                            if j == 9 and d < init_clear:
                                init_clear = d
                    if raw_hit:
                        break
                if raw_hit:
                    stats["fail_raw_overlap"] += 1
                    continue
                if init_clear < 0.30 or min_clear_exec < 0.05:
                    stats["fail_low_clearance"] += 1
                    continue
                if near50_t0 < 2 or len(unique_near50) < 5:
                    stats["fail_too_sparse_traffic"] += 1
                    continue

                # Gate D: verify clean causal OBB ego vs raw background 4-corners also has ZERO collisions
                ego_states = build_causal_track_states(fmap, frames_210, fallback_yaw=rt["entry"]["heading_rad"])
                max_yaw_step = max(abs(math.degrees(wrap_angle(ego_states[j][2] - ego_states[j - 1][2]))) for j in range(1, 210))
                if max_yaw_step > 20.0:
                    stats["fail_yaw_jump"] += 1
                    continue
                obb_hit = False
                for j in range(10, 210):
                    t = frames_210[j]
                    z = ego_states[j]
                    ec_obb = obb_corners_np(z[0], z[1], z[2], z[5], z[6])
                    for oid, orec in by_frame[t].items():
                        if oid == vid_s:
                            continue
                        if math.hypot(orec[0] - z[0], orec[1] - z[1]) > 20.0:
                            continue
                        if sat_overlap_quads(ec_obb, orec[3]):
                            obb_hit = True
                            break
                    if obb_hit:
                        break
                if obb_hit:
                    stats["fail_obb_ego_overlap"] += 1
                    continue

                # Compute kinematics diagnostics (raw vs smoothed)
                v_raw = np.array([math.hypot(z[3], z[4]) for z in ego_states[9:]], dtype=float)
                a_raw = np.diff(v_raw, prepend=math.hypot(ego_states[8][3], ego_states[8][4])) * 10.0
                j_raw = float(np.mean(np.abs(np.diff(a_raw)) * 10.0))
                v_sm = gaussian_smooth_1d(np.hypot(np.diff(xy_210[8:, 0]), np.diff(xy_210[8:, 1])) * 10.0, sigma=1.5)
                a_sm = np.diff(v_sm) * 10.0
                j_sm = float(np.mean(np.abs(np.diff(a_sm)) * 10.0))
                # Raw 2nd-diff position jitter p50/p95
                d2p = np.linalg.norm(xy_210[11:] - 2 * xy_210[10:-1] + xy_210[9:-2], axis=1)
                d2p_p50 = float(np.median(d2p))
                d2p_p95 = float(np.percentile(d2p, 95))
                ds_arc = float(gline.project(Point(xy_210[-1])) - gline.project(Point(xy_210[9])))
                if ds_arc < 25.0:
                    stats["fail_short_progress"] += 1
                    continue

                stats["passed"] += 1
                candidates.append(dict(
                    site=site,
                    ego_id=vid_s,
                    route_id=route_id,
                    maneuver=rt["maneuver"],
                    support=rt["support"],
                    start_frame=st,
                    first_frame=first_f,
                    last_frame=last_f,
                    entry_s=round(prog["entry_s"], 2),
                    exit_s=round(prog["exit_s"], 2),
                    completed_s=round(prog["completed_s"], 2),
                    heading_error_deg=round(prog["heading_error_deg"], 2),
                    ds_m=round(ds_arc, 2),
                    length_m=round(tr["L"], 3),
                    width_m=round(tr["W"], 3),
                    init_clearance_m=round(init_clear, 3),
                    min_clearance_m=round(min_clear_exec, 3),
                    near50_t0=near50_t0,
                    unique_near50=len(unique_near50),
                    strict_road_ok=strict_road_ok,
                    max_ctr_out_m=round(max_ctr_out, 3),
                    max_road_out_m=round(max_road_out, 3),
                    max_guide_off_m=round(max_guide_off, 2),
                    max_gdiff_m=round(max_gdiff, 3),
                    max_step_m=round(float(steps.max()), 3),
                    max_yaw_step_deg=round(max_yaw_step, 2),
                    raw_jerk=round(j_raw, 2),
                    smooth_jerk=round(j_sm, 2),
                    d2p_p50_m=round(d2p_p50, 4),
                    d2p_p95_m=round(d2p_p95, 4),
                    guide_remaining_m=round(glen - end_s, 2),
                    mean_speed_mps=round(float(v_raw[1:].mean()), 2),
                    stop_s=round(float(np.sum(v_raw[1:] < 0.5) * 0.1), 1),
                ))
                break  # at most 1 mission per (ego, junction crossing)

    print(f"[{site}] stats={dict(stats)}", flush=True)
    return dict(site=site, md5=md5, source=f"Hurong_20220617_{site}_F2.zip", routes=routes, stats=dict(stats), candidates=candidates)


def select_balanced_roster(
    all_cands,
    per_site_cap=10,
    per_maneuver_cap=10,
    per_route_cap=6,
    max_total=30,
    min_clr=0.15,
    max_goff=4.0,
    max_d95=0.65,
    strict_road_only=True,
):
    """Deterministic, model-blind balanced selection across sites, routes & maneuvers.

    Guarantees disjoint ego IDs and disjoint time windows (>=1 s gap) per site.
    """
    pool = [
        c for c in all_cands
        if (not strict_road_only or c["strict_road_ok"])
        and c["min_clearance_m"] >= min_clr
        and c["max_guide_off_m"] <= max_goff
        and c["d2p_p95_m"] <= max_d95
    ]
    pool.sort(key=lambda c: (
        round(c["d2p_p95_m"], 2),
        -min(c["unique_near50"], 45),
        -min(c["support"], 20),
        c["start_frame"],
        int(c["ego_id"]),
    ))
    selected = []
    used_windows = collections.defaultdict(list)  # site -> [(first, last)]
    used_egos = collections.defaultdict(set)
    site_counts = collections.Counter()
    maneuver_counts = collections.Counter()
    route_counts = collections.Counter()
    sm_counts = collections.Counter()

    for max_sm in (1, 2, 3, 4, 6, 8, 12):
        for c in pool:
            if len(selected) >= max_total:
                break
            site, man, rt = c["site"], c["maneuver"], (c["site"], c["route_id"])
            if maneuver_counts[man] >= per_maneuver_cap:
                continue
            if site_counts[site] >= per_site_cap or route_counts[rt] >= per_route_cap or sm_counts[(site, man)] >= max_sm:
                continue
            if c["ego_id"] in used_egos[site]:
                continue
            if any(not (c["last_frame"] + 10 < a or c["first_frame"] - 10 > b) for a, b in used_windows[site]):
                continue
            selected.append(c)
            used_windows[site].append((c["first_frame"], c["last_frame"]))
            used_egos[site].add(c["ego_id"])
            site_counts[site] += 1
            maneuver_counts[man] += 1
            route_counts[rt] += 1
            sm_counts[(site, man)] += 1

    m_code = {"Left Turn": "L", "Straight Ahead": "S", "Right Turn": "R"}
    seq = collections.Counter()
    selected.sort(key=lambda c: (c["site"], m_code[c["maneuver"]], c["start_frame"]))
    out = []
    for c in selected:
        prefix = f"{c['site']}_{m_code[c['maneuver']]}"
        seq[prefix] += 1
        out.append(dict(c, id=f"{prefix}{seq[prefix]:02d}"))
    return out


def export_pack(raw_dir, maps_dir, cont_dir, selected, out_dir, track_id="hurong-20s-v2026.1228"):
    out_dir = Path(out_dir)
    (out_dir / "inputs").mkdir(parents=True, exist_ok=True)
    (out_dir / "referee").mkdir(parents=True, exist_ok=True)
    (out_dir / "road_boundaries").mkdir(parents=True, exist_ok=True)

    by_site = collections.defaultdict(list)
    for c in selected:
        by_site[c["site"]].append(c)

    files_sha = {}
    admission = {}
    scene_ids = []
    for site in sorted(by_site.keys()):
        mp = json.loads((Path(maps_dir) / f"{site}.json").read_text())
        cont = json.loads((Path(cont_dir) / f"{site}.json").read_text())
        x_sign = int(mp["x_sign"])
        routes = build_site_routes(site, mp)
        _, closed_road = build_road_union(mp)
        road_polys = []
        for g in sh.get_parts(closed_road):
            if g.geom_type != "Polygon" or g.area <= 1.0:
                continue
            outer = np.round(np.asarray(g.exterior.coords, float), 4).tolist()
            holes = [np.round(np.asarray(h.coords, float), 4).tolist() for h in g.interiors if len(h.coords) >= 4]
            road_polys.append(dict(outer=outer, holes=holes))
        rbp = out_dir / "road_boundaries" / f"{site}.json"
        rbp.write_text(json.dumps(dict(site=site, method="union_all(regions).buffer(1.2).buffer(-1.2)", polygons=road_polys), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        files_sha[f"road_boundaries/{site}.json"] = sha256_bytes(rbp.read_bytes())

        _, md5, by_frame, tracks = load_site_f2(raw_dir, site, x_sign)

        for c in by_site[site]:
            sid = c["id"]
            scene_ids.append(sid)
            rt = routes[c["route_id"]]
            first_f, last_f = c["first_frame"], c["last_frame"]
            frames_210 = list(range(first_f, last_f + 1))
            ego_id = c["ego_id"]

            # Strictly causal ego 210 states
            ego_210 = build_causal_track_states(tracks[ego_id]["fmap"], frames_210, fallback_yaw=rt["entry"]["heading_rad"])
            ego_corners_210 = [np.round(tracks[ego_id]["fmap"][t][3], 4).tolist() for t in frames_210]

            # Build strictly causal background states & raw 4-corners for all other valid vehicles
            all_oids = set()
            for t in frames_210:
                all_oids.update(by_frame[t].keys())
            all_oids.discard(ego_id)
            oid_states = {}
            for oid in sorted(all_oids, key=int):
                oid_states[oid] = build_causal_track_states(tracks[oid]["fmap"], frames_210, fallback_yaw=None)

            bg_states = []
            bg_corners = []
            for j, t in enumerate(frames_210):
                fr_s = {}
                fr_c = {}
                for oid, st_list in oid_states.items():
                    st = st_list[j]
                    if st is not None:
                        fr_s[oid] = st
                        fr_c[oid] = np.round(tracks[oid]["fmap"][t][3], 4).tolist()
                bg_states.append(fr_s)
                bg_corners.append(fr_c)

            guide = list(mp["movements"][c["route_id"]]["center"]) + list(cont.get(c["route_id"], []))
            mission = dict(
                id=sid,
                map_id=site,
                route_id=c["route_id"],
                roads=rt["roads"],
                maneuver=rt["maneuver"],
                entry=rt["entry"],
                goal=rt["goal"],
                goal_road_id=rt["goal_road_id"],
                junction_id=rt["junction_id"],
                support=rt["support"],
                grade=rt["grade"],
                success="ordered entry and directed goal crossing, heading error <= 45 degrees, advance 1 m beyond goal",
                history_steps=10,
                execution_steps=200,
                dt_s=0.1,
                replan_steps=5,
                open_loop_steps=30,
            )
            # PUBLIC input: NO future fields!
            pub = dict(
                schema_version="2.0",
                track=track_id,
                id=sid,
                ego_id=ego_id,
                mission=mission,
                map=mp,
                continuations=cont,
                guide=guide,
                guide_meta=dict(support=rt["support"], route_id=c["route_id"], source_md5=md5),
                history=ego_210[:10],
            )
            ip = out_dir / "inputs" / f"{sid}.json"
            ip.write_text(json.dumps(pub, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")

            # PRIVATE referee: includes exact raw SWIFTraj 4-corners for polygon SAT scoring
            ref = dict(
                schema_version="2.0",
                history=ego_210[:10],
                history_corners=ego_corners_210[:10],
                background=bg_states,
                background_corners=bg_corners,
                logged=ego_210[9:],
                logged_corners=ego_corners_210[9:],
                history_speed_prev=math.hypot(ego_210[8][3], ego_210[8][4]),
                source=dict(file=f"Hurong_20220617_{site}_F2.zip", md5=md5, ego_id=ego_id, first_frame=first_f, start_frame=c["start_frame"], last_frame=last_f),
            )
            rp = out_dir / "referee" / f"{sid}.json.gz"
            write_gz_deterministic(rp, ref)
            files_sha[f"inputs/{sid}.json"] = sha256_bytes(ip.read_bytes())
            files_sha[f"referee/{sid}.json.gz"] = sha256_bytes(rp.read_bytes())

            admission[sid] = dict(
                eligibility="clean_v2026.1228",
                permitted=True,
                site=site,
                ego_id=ego_id,
                first_frame=first_f,
                start_frame=c["start_frame"],
                last_frame=last_f,
                maneuver=c["maneuver"],
                route_id=c["route_id"],
                support=c["support"],
                strict_road_ok=c["strict_road_ok"],
                max_ctr_out_m=c["max_ctr_out_m"],
                max_road_out_m=c["max_road_out_m"],
                init_clearance_m=c["init_clearance_m"],
                min_clearance_m=c["min_clearance_m"],
                near50_t0=c["near50_t0"],
                unique_near50=c["unique_near50"],
                d2p_p50_m=c["d2p_p50_m"],
                d2p_p95_m=c["d2p_p95_m"],
                max_gdiff_m=c["max_gdiff_m"],
                max_step_m=c["max_step_m"],
                max_yaw_step_deg=c["max_yaw_step_deg"],
                raw_jerk=c["raw_jerk"],
                smooth_jerk=c["smooth_jerk"],
                completed_s=c["completed_s"],
                heading_error_deg=c["heading_error_deg"],
                ds_m=c["ds_m"],
                guide_remaining_m=c["guide_remaining_m"],
                max_guide_off_m=c["max_guide_off_m"],
                mean_speed_mps=c["mean_speed_mps"],
                stop_s=c["stop_s"],
                length_m=c["length_m"],
                width_m=c["width_m"],
            )
        print(f"Exported {len(by_site[site])} scenes for {site}", flush=True)

    manifest = dict(
        schema_version="2.0",
        track=track_id,
        title=f"Tactics-Drive-Bench · Hurong-30 ({track_id}, verified clean 20 s intersection missions)",
        scenes=scene_ids,
        admission=admission,
        cohorts=dict(
            all=f"All {len(scene_ids)} raw-corner-clean, seam-closed road-contained, actor/window-disjoint 20 s missions.",
            medium_jitter="Subset with 2nd-diff corner-centroid jitter p95 <= 0.40 m.",
            note_jitter="SWIFTraj ground_corners are raw 10 Hz detection boxes (higher frame-to-frame jitter than E1/E2 smoothed ground_x/y); referee collision uses exact raw 4-corners, and Human Log comfort should report smoothed jerk separately.",
        ),
        collision_geometry="raw_swiftraj_4_corners_sat",
        boundary_geometry="f1_annotated_road_union_buffer_close_1.2m",
        boundary_tolerance_m=0.05,
        heading_method="ground_corners_long_axis_causal_hysteresis_5frames_1.5mps_1.5m",
        selection_rule=dict(
            max_total=len(scene_ids),
            strict_road_only=True,
            min_clearance_m=0.15,
            init_clearance_m=0.30,
            max_guide_off_m=4.0,
            max_d2p_p95_m=0.65,
            min_near50_t0=2,
            min_unique_near50=5,
            min_route_support=3,
            disjoint_window_gap_frames=10,
            balanced_by_maneuver=True,
            model_blind=True,
        ),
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
        files_sha256=files_sha,
    )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote manifest with {len(scene_ids)} scenes to {out_dir}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--maps", required=True)
    ap.add_argument("--cont", required=True)
    ap.add_argument("--audit-out", required=True)
    ap.add_argument("--export-out", default=None)
    ap.add_argument("--sites", default=",".join(SITES))
    ap.add_argument("--per-site-cap", type=int, default=10)
    ap.add_argument("--per-maneuver-cap", type=int, default=10)
    ap.add_argument("--per-route-cap", type=int, default=6)
    ap.add_argument("--max-total", type=int, default=30)
    ap.add_argument("--from-census", default=None, help="Skip mining and export directly from an existing census JSON")
    a = ap.parse_args()

    if a.from_census:
        all_cands = json.loads(Path(a.from_census).read_text())["candidates"]
    else:
        sites = [s.strip() for s in a.sites.split(",") if s.strip()]
        results = [mine_site(a.raw, a.maps, a.cont, s) for s in sites]
        all_cands = [c for r in results for c in r["candidates"]]
        Path(a.audit_out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.audit_out).write_text(json.dumps(dict(sites={r["site"]: r["stats"] for r in results}, total_candidates=len(all_cands), candidates=all_cands), indent=2) + "\n", encoding="utf-8")

    print("\n=== CANDIDATE POOL SUMMARY ===")
    by_s = collections.Counter(c["site"] for c in all_cands)
    by_m = collections.Counter(c["maneuver"] for c in all_cands)
    by_sm = collections.Counter((c["site"], c["maneuver"]) for c in all_cands)
    print(f"Total passed all strict gates: {len(all_cands)}")
    print("By site:", dict(sorted(by_s.items())))
    print("By maneuver:", dict(sorted(by_m.items())))
    print("By (site, maneuver):", dict(sorted(by_sm.items())))

    selected = select_balanced_roster(
        all_cands,
        per_site_cap=a.per_site_cap,
        per_maneuver_cap=a.per_maneuver_cap,
        per_route_cap=a.per_route_cap,
        max_total=a.max_total,
    )
    print(f"\nSelected balanced disjoint roster: {len(selected)} scenes")
    print("  by site:", dict(sorted(collections.Counter(c["site"] for c in selected).items())))
    print("  by maneuver:", dict(sorted(collections.Counter(c["maneuver"] for c in selected).items())))
    print("  strict_road_ok:", sum(1 for c in selected if c["strict_road_ok"]), "/", len(selected))
    print("  max_d2p_p95:", max(c["d2p_p95_m"] for c in selected) if selected else None)

    if a.export_out:
        export_pack(a.raw, a.maps, a.cont, selected, a.export_out)


if __name__ == "__main__":
    main()
