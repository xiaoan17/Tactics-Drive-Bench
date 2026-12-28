"""Template for plugging a custom planner into Tactics-Drive-Bench.

Run locally:
    python3 -m tactics_bench run --policy examples/custom_policy_template.py \
        --scene all --out results/my-custom-method --model-name "My Method"

Policy contract
---------------
`plan(obs)` (or `make_policy()` returning a callable) receives ONE dictionary `obs`
containing ONLY causal model-visible information:

- obs["t_s"], obs["step"] : elapsed closed-loop time in seconds and 10 Hz step index.
- obs["scene_id"]         : mission identifier, e.g. "D2_L".
- obs["ego"]              : 10 x [x, y, heading, vx, vy, length, width] in global local-metric
                            coordinates (last 0.9 s ending at current time).
- obs["neighbors"]        : dict mapping neighbor ID (str) -> list of 10 states (same 7-tuple
                            format) or None for missing history frames. Causally filtered
                            (v0.2.1 protocol by default), at most 16 vehicles within 50 m.
- obs["mission"]          : mission dict with maneuver ('Left Turn', 'Right Turn', 'Straight Ahead'),
                            entry/goal portal segments, goal_road_id, etc.
- obs["nav"]              : {
                              "phase": "approach" | "crossing" | "leaving" | "complete",
                              "command": maneuver text,
                              "action": maneuver or "FOLLOW_EXIT_ROAD",
                              "target_road": goal road ID (str),
                              "local_route": [[x, y], ...] guide points up to 50 m ahead,
                              "arc_m": current arc length on guide,
                              "remaining_to_map_end_m": float
                            }
- obs["corridor_half_width_m"] : 3.5 (CLS* corridor proxy half-width).
- obs["guide"]            : assigned static guide reference polyline [[x, y], ...] (navigation info).

Return value
------------
30 x [x, y] finite global coordinates at 10 Hz for t+0.1 ... t+3.0 s (or a dict containing
{"preview": [...30x2...]}). The arena executes the first 5 points via the shared C2 tracker.
Never read `benchmarks/hurong-19/referee/` inside a policy: doing so is data leakage.
"""


def plan(obs):
    """Pure-pursuit style reference follower (smoke-test example, not a competitive SOTA entry)."""
    import math
    from tactics_bench.geometry import interpolate_polyline, polyline_metrics, project_polyline

    guide = obs["guide"]
    s_list, _ = polyline_metrics(guide)
    z = obs["ego"][-1]
    s_now = project_polyline(z[0], z[1], guide, s_list)[0]
    v = math.hypot(z[3], z[4])
    x0, y0 = z[0], z[1]
    out = []
    for i in range(1, 31):
        s = min(s_now + max(v, 2.0) * (i * 0.1), s_list[-1])
        (px, py), _ = interpolate_polyline(guide, s, s_list)
        # Blend reference centerline with current position slightly to avoid lateral jumps
        alpha = min(1.0, (i * 0.1) / 1.0)
        out.append([x0 + (px - x0) * alpha, y0 + (py - y0) * alpha])
    return out
