"""Rule-based reference policies (same interface as public policy(obs))."""
import math


def constant_velocity(obs):
    z = obs["ego"][-1]
    return [[z[0] + i * z[3] * 0.1, z[1] + i * z[4] * 0.1] for i in range(1, 31)]


def stationary(obs):
    z = obs["ego"][-1]
    return [[z[0], z[1]] for _ in range(30)]


def follow(obs):
    """Untrained geometry follower: initial speed along guide, decay initial lateral offset."""
    from .geometry import polyline_metrics, interpolate_polyline
    guide = obs["guide"]
    s_list, length = polyline_metrics(guide)
    z = obs["ego"][-1]
    v = math.hypot(z[3], z[4])
    s_now = obs["nav"]["arc_m"]
    # nearest point on guide
    _, _ = s_list, length
    from .geometry import project_polyline
    s_proj, _ = project_polyline(z[0], z[1], guide, s_list)
    (qx, qy), _ = interpolate_polyline(guide, s_proj, s_list)
    ox, oy = z[0] - qx, z[1] - qy
    out = []
    for i in range(1, 31):
        dt = i * 0.1
        ds = min(v * dt, max(0.0, length - s_proj))
        (px, py), _ = interpolate_polyline(guide, s_proj + ds, s_list)
        decay = math.exp(-ds / 15.0)
        out.append([px + ox * decay, py + oy * decay])
    return out


POLICIES = {"cv": constant_velocity, "follow": follow, "stop": stationary}
