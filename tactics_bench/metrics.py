"""CLS* and closed-loop metrics, matching Tactics-Drive-Bench Replay rating protocol."""
import math
from .geometry import obb_corners, obb_distance, obb_overlap, poly_in_road_union, project_polyline, polyline_metrics


def clip(x, lo, hi):
    return max(lo, min(hi, x))


def compute_series(ego_states, bg_frames, guide, half_width, history_speed, bg_corners=None, ego_corners=None, road_union=None, boundary_tol=0.05):
    """Compute per-step time series over 201 ego poses (t = 0.0 .. 20.0 s, 10 Hz).

    For legacy hurong-19 packs (bg_corners=None, road_union=None), uses reconstructed
    OBBs and +/-half_width corridor around guide. For v2026.1228+ packs, uses exact raw
    4-corner polygons for SAT collision/clearance and real road_union polygons for off-road.
    """
    s_list, _ = polyline_metrics(guide)
    n = len(ego_states)
    boxes = [list(ego_corners[j]) for j in range(n)] if ego_corners is not None else [obb_corners(z[0], z[1], z[2], z[5], z[6]) for z in ego_states]
    clear = [50.0] * n
    ttime = [10.0] * n
    hits = [[] for _ in range(n)]
    off = [False] * n
    for j in range(n):
        eg = boxes[j]
        if road_union is not None:
            off[j] = not poly_in_road_union(eg, road_union, tol=boundary_tol)
        else:
            # legacy corridor check: all 4 corners within half_width of guide polyline
            in_corr = True
            for px, py in eg:
                if project_polyline(px, py, guide, s_list)[1] > half_width + 1e-7:
                    in_corr = False
                    break
            off[j] = not in_corr
        frame = bg_frames[j] if j < len(bg_frames) else {}
        cframe = bg_corners[j] if (bg_corners is not None and j < len(bg_corners)) else None
        for vid, b in frame.items():
            dx0, dy0 = b[0] - ego_states[j][0], b[1] - ego_states[j][1]
            d2 = dx0 * dx0 + dy0 * dy0
            half_diag_sum = 0.5 * (math.hypot(b[5], b[6]) + math.hypot(ego_states[j][5], ego_states[j][6]))
            lb = math.sqrt(d2) - half_diag_sum if d2 > half_diag_sum * half_diag_sum else 0.0
            if lb > clear[j] and lb > 50.0:
                continue
            bc = cframe[vid] if (cframe is not None and vid in cframe) else obb_corners(b[0], b[1], b[2], b[5], b[6])
            sep = obb_distance(eg, bc)
            if sep <= 1e-9:
                sep = 0.0
                hits[j].append(str(vid))
            relx, rely = b[0] - ego_states[j][0], b[1] - ego_states[j][1]
            d = max(math.hypot(relx, rely), 1e-12)
            closing = (relx * (ego_states[j][3] - b[3]) + rely * (ego_states[j][4] - b[4])) / d
            ttc = 0.0 if sep == 0.0 else min(10.0, sep / closing if closing > 1e-6 else 10.0)
            if sep < clear[j]:
                clear[j] = sep
            if ttc < ttime[j]:
                ttime[j] = ttc
    v = [math.hypot(z[3], z[4]) for z in ego_states]
    a = [0.0] * n
    for i in range(n):
        prev = history_speed if i == 0 else v[i - 1]
        a[i] = (v[i] - prev) * 10.0
    jerk = [0.0] * n
    for i in range(1, n):
        jerk[i] = (a[i] - a[i - 1]) * 10.0
    arc = [project_polyline(z[0], z[1], guide, s_list)[0] for z in ego_states]
    dist = [project_polyline(z[0], z[1], guide, s_list)[1] for z in ego_states]
    hit = [bool(h) for h in hits]
    return dict(v=v, a=a, j=jerk, arc=arc, dist=dist, clear=clear, ttc=ttime, off=off, hit=hit, hits=hits)


def forward_cross(a, b, portal):
    seg = portal["segment"]
    x, y = seg[0]
    wx, wy = seg[1][0] - x, seg[1][1] - y
    nx, ny = portal["normal"]
    s = (a[0] - x) * nx + (a[1] - y) * ny
    vx, vy = b[0] - a[0], b[1] - a[1]
    v = vx * nx + vy * ny
    if not (v > 1e-6 and -v <= s < 0):
        return False
    qx = (a[0] - (s / v) * vx) - x
    qy = (a[1] - (s / v) * vy) - y
    f = (qx * wx + qy * wy) / (wx * wx + wy * wy)
    return 0.0 <= f <= 1.0


def mission_progress(ego_states, mission):
    """Ordered portal crossing check (pure Python port of drive.progress)."""
    entry = exit_at = finish = None
    err = None
    end = mission["goal"]
    nx, ny = end["normal"]
    for j in range(1, len(ego_states)):
        a = ego_states[j - 1][:2]
        b = ego_states[j][:2]
        if entry is None:
            if forward_cross(a, b, mission["entry"]):
                entry = j
            continue
        if exit_at is None and forward_cross(a, b, end):
            ref = ego_states[max(j - 5, 0)]
            vx, vy = b[0] - ref[0], b[1] - ref[1]
            e = abs(math.atan2(math.sin(math.atan2(vy, vx) - end["heading_rad"]), math.cos(math.atan2(vy, vx) - end["heading_rad"])))
            if math.hypot(vx, vy) > 0.15 and e <= math.pi / 4:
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
        entry_s=None if entry is None else entry / 10,
        exit_s=None if exit_at is None else exit_at / 10,
        completed_s=None if finish is None else finish / 10,
        heading_error_deg=err,
    )


def rating(series, logged, start, end):
    """Score steps start+1 .. end inclusive (full run: 0..200 -> steps 1..200)."""
    sl = slice(start + 1, end + 1)
    col = series["hit"][sl]
    off = series["off"][sl]
    delta = series["arc"][end] - series["arc"][start]
    target = logged["arc"][end] - logged["arc"][start]
    acc = sum(abs(x) for x in series["a"][sl]) / len(col)
    jerk = sum(abs(x) for x in series["j"][sl]) / len(col)
    clearance = min(series["clear"][sl])
    ttc = min(series["ttc"][sl])
    prog = 45.0 * clip(delta / max(2.0, target), 0.0, 1.0)
    gap = 35.0 * clip(clearance / 1.5, 0.0, 1.0)
    comfort = 20.0 * clip(1.0 - jerk / 4.1, 0.0, 1.0)
    cls = 0.0 if (any(col) or any(off)) else float(prog + gap + comfort)

    def first_idx(mask):
        return (start + 1 + next(i for i, v in enumerate(mask) if v)) / 10.0 if any(mask) else None

    return dict(
        cls=cls,
        col=int(any(col)),
        off=int(any(off)),
        nc=sum(1 for x in col if x),
        no=sum(1 for x in off if x),
        tc=first_idx(col),
        to=first_idx(off),
        cmin=clearance,
        ttc=ttc,
        ds=delta,
        logged=target,
        ratio=clip(delta / max(1.0, target), 0.0, 1.2),
        acc=acc,
        jerk=jerk,
        speed=sum(series["v"][sl]) / len(col),
        stop=sum(1 for x in series["v"][sl] if x < 0.5) * 0.1,
        progressPts=prog,
        gapPts=gap,
        comfortPts=comfort,
    )


SUMMARY_KEYS = ("cls", "col", "off", "nc", "no", "cmin", "ttc", "ds", "logged", "ratio", "acc", "jerk", "speed", "stop")


def aggregate_runs(rows):
    """Average per-scenario (or per-window) score rows; zeroing already applied per row."""
    out = {k: sum(r[k] for r in rows) / len(rows) for k in SUMMARY_KEYS} if rows else {}
    if rows and "completed" in rows[0] and rows[0]["completed"] is not None:
        out["completed"] = sum(int(bool(r["completed"])) for r in rows) / len(rows)
        out["completed_s"] = None
        fin = [r["completed_s"] for r in rows if r.get("completed_s") is not None]
        out["completed_time_mean_s"] = sum(fin) / len(fin) if fin else None
    return out
