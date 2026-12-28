"""20-second closed-loop arena (40 replans, 0.5 s period, C2 smooth tracker)."""
import math
from .tracker import C2KinematicSmoothTracker
from .stabilize import Traffic
from .pack import make_observation
from .metrics import compute_series, rating, mission_progress, aggregate_runs


def _polyline_metrics_local(points):
    from .geometry import polyline_metrics
    return polyline_metrics(points)


def track_c2(hist, xy):
    """Execute first 5 of 30 global XY points via C2KinematicSmoothTracker (v0.2.1 run.track)."""
    z = hist[-1]
    p = hist[-2]
    x, y, h, u, v, L, W = z
    acc = (math.hypot(u, v) - math.hypot(p[3], p[4])) * 10.0
    yr = math.remainder(h - p[2], math.tau) * 10.0
    co, si = math.cos(h), math.sin(h)
    if len(xy) != 30:
        raise ValueError("Require 30 XY points")
    local = []
    for q in xy:
        dx, dy = q[0] - x, q[1] - y
        if not (math.isfinite(dx) and math.isfinite(dy)):
            raise ValueError("Non-finite plan point")
        local.append((dx * co + dy * si, -dx * si + dy * co))
    vel_local = (u * co + v * si, -u * si + v * co)
    tracker = C2KinematicSmoothTracker(jerk_max=None).reset(local, vel_local, prev_accel=acc, prev_yaw_rate=yr)
    states, controls = [], []
    for _ in range(5):
        X, Y, theta, speed, a, yrate = tracker.step()
        ah = math.atan2(math.sin(h + theta), math.cos(h + theta))
        states.append([x + co * X - si * Y, y + si * X + co * Y, ah, speed * math.cos(ah), speed * math.sin(ah), L, W])
        controls.append([a, yrate])
    return states, controls


def run_closed_loop(pack, k, policy, filter_traffic=True):
    """Run one 20 s episode. policy(obs) -> 30x2 global XY (or dict with 'preview')."""
    data = pack.referee(k)
    bg = data["background"]
    hist = [list(z) for z in data["history"]]
    filtered_cache = Traffic() if filter_traffic else None
    calls = []
    for j in range(40):
        t = j * 5
        filtered_values = filtered_cache.until(bg, t + 9) if filter_traffic else bg
        obs = make_observation(pack, k, hist, bg, filtered_values, t)
        raw_ret = policy(obs)
        info = {}
        if isinstance(raw_ret, dict):
            info = {kk: raw_ret[kk] for kk in raw_ret if kk != "preview"}
            xy = raw_ret["preview"]
        else:
            xy = raw_ret
        exec_states, controls = track_c2(hist, xy)
        hist.extend(exec_states)
        calls.append(dict(t=t, info=info, preview=[[float(a), float(b)] for a, b in xy]))
    return hist[9:], calls


def score_trajectory(pack, k, ego_states, ego_corners=None):
    """Compute 20 s CLS* and 18 sliding 3 s CLS* windows on executed ego trajectory."""
    ref = pack.referee(k)
    bg_scored = ref["background"][9:]
    bg_corners = ref["background_corners"][9:] if "background_corners" in ref else None
    log_corners = ref.get("logged_corners")
    road_union = pack.road_union(k)
    btol = pack.boundary_tolerance_m()
    logged_states = ref["logged"]
    guide = pack.guide(k)
    history_speed = ref["history_speed_prev"]
    series = compute_series(ego_states, bg_scored, guide, 3.5, history_speed, bg_corners=bg_corners, ego_corners=ego_corners, road_union=road_union, boundary_tol=btol)
    log_series = compute_series(logged_states, bg_scored, guide, 3.5, history_speed, bg_corners=bg_corners, ego_corners=log_corners, road_union=road_union, boundary_tol=btol)
    full = rating(series, log_series, 0, 200)
    mission = mission_progress(ego_states, pack.scene_input(k)["mission"])
    windows = []
    for start in range(0, 171, 10):
        w = rating(series, log_series, start, start + 30)
        windows.append(w)
    out = dict(full)
    out["completed"] = int(mission["completed_s"] is not None)
    out["completed_s"] = mission["completed_s"]
    out["phase"] = mission["phase"]
    out["windows_3s_mean_cls"] = sum(w["cls"] for w in windows) / len(windows)
    out["windows_3s"] = windows
    return out
