"""Text scene encoding for LLM planners. Uses only model-visible causal observation."""
import json
import math
from pathlib import Path

SYSTEM_PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "llm_system_v1.txt"


def load_system_prompt():
    return SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()


def _wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def to_local(px, py, heading, x0, y0, h0):
    dx, dy = px - x0, py - y0
    c, s = math.cos(h0), math.sin(h0)
    return dx * c + dy * s, -dx * s + dy * c


def interp6_to_30(xy6):
    """Linear interpolation from 6 waypoints at steps 5,10,15,20,25,30 (t=0.5..3.0 s) to 30 steps."""
    knots = [0, 5, 10, 15, 20, 25, 30]
    vals = [[0.0, 0.0]] + [[float(p[0]), float(p[1])] for p in xy6]
    out = []
    for step in range(1, 31):
        for seg in range(6):
            if step <= knots[seg + 1]:
                span = knots[seg + 1] - knots[seg]
                f = (step - knots[seg]) / span
                out.append([
                    vals[seg][0] + f * (vals[seg + 1][0] - vals[seg][0]),
                    vals[seg][1] + f * (vals[seg + 1][1] - vals[seg][1]),
                ])
                break
    return out


def local_xy6_to_world30(xy6, ego_pose):
    x0, y0, h0 = ego_pose[0], ego_pose[1], ego_pose[2]
    c, s = math.cos(h0), math.sin(h0)
    out = []
    for lx, ly in interp6_to_30(xy6):
        out.append([x0 + c * lx - s * ly, y0 + s * lx + c * ly])
    return out


def render_user_prompt(obs):
    """Build compact structured text prompt from model-visible observation only."""
    z = obs["ego"][-1]
    x0, y0, h0 = z[0], z[1], z[2]
    vx0, vy0 = z[3], z[4]
    lvx0, lvy0 = to_local(vx0, vy0, h0, 0.0, 0.0, h0)
    L, W = z[5], z[6]
    lines = []
    lines.append("1. 自车状态（当前自车坐标系：x 向前，y 向左，单位 m；航向 rad）：")
    lines.append(f"- 车长×车宽 (L, W): ({L:.3f}, {W:.3f})")
    for idx, st in enumerate(obs["ego"]):
        t_rel = (idx - 9) * 0.1
        lx, ly = to_local(st[0], st[1], st[2], x0, y0, h0)
        lvx, lvy = to_local(st[3], st[4], st[2], 0.0, 0.0, h0)
        lh = _wrap(st[2] - h0)
        tag = "t-0s (当前)" if idx == 9 else f"t{t_rel:+.1f}s"
        lines.append(f"- {tag}: pos=({lx:.3f}, {ly:.3f}), heading={lh:.3f}, vel=({lvx:.3f}, {lvy:.3f})")
    lines.append(
        f"2. 导航任务：任务意图 maneuver={obs['nav']['command']}，当前阶段 phase={obs['nav']['phase']}，"
        f"当前引导指令 action={obs['nav']['action']}，目标出口道路编号={obs['nav']['target_road']}。"
        f"当前自车速度 vx={lvx0:.3f} m/s, vy={lvy0:.3f} m/s。"
    )
    hw = float(obs.get("corridor_half_width_m", 3.5))
    lines.append(
        f"3. 参考路线（前方 local_route 点，已转换到当前自车坐标系，元组格式为 (x, y | left_w, right_w)，"
        f"走廊半宽 left_w/right_w 单位 m）："
    )
    route_items = []
    for px, py in obs["nav"]["local_route"][::2]:
        lx, ly = to_local(px, py, h0, x0, y0, h0)
        route_items.append(f"({lx:.2f}, {ly:.2f} | {hw:.2f}, {hw:.2f})")
    lines.append("  " + " -> ".join(route_items) if route_items else "  (参考线已到达末端，沿最后已知行驶方向驶向目标出口)")

    lines.append("4. 周围交通参与者（因果滤波历史，最近 0.9 秒；当前位置与速度基于最近有效观测）：")
    nb_rows = []
    for vid, seq in obs["neighbors"].items():
        valid = [(i, q) for i, q in enumerate(seq) if q is not None]
        if not valid:
            continue
        last_i, cur = valid[-1]
        first_i, first_q = valid[0]
        lx, ly = to_local(cur[0], cur[1], cur[2], x0, y0, h0)
        lvx, lvy = to_local(cur[3], cur[4], cur[2], 0.0, 0.0, h0)
        speed = math.hypot(lvx, lvy)
        lh = _wrap(cur[2] - h0)
        dx, dy = to_local(cur[0] - first_q[0], cur[1] - first_q[1], cur[2], 0.0, 0.0, h0)
        elapsed = max(0.1, (last_i - first_i) * 0.1)
        dist = math.hypot(lx, ly)
        nb_rows.append((dist, f"  - id={vid} | 相对位置=({lx:.2f}, {ly:.2f}) | 距离={dist:.1f}m | 航向={lh:.2f} | 速度={speed:.2f}m/s (vx={lvx:.2f}, vy={lvy:.2f}) "
                              f"| 近{elapsed:.1f}s自车系位移=({dx:.2f}, {dy:.2f})m | 尺寸(L,W)=({cur[5]:.2f}, {cur[6]:.2f})"))
    nb_rows.sort(key=lambda r: r[0])
    if nb_rows:
        lines.extend(r[1] for r in nb_rows[:16])
    else:
        lines.append("  - 当前 50 m 范围内无已观测到的其他车辆。")
    lines.append("请综合前后方交通参与者相对速度判断加减速时机，既避免主动追尾前车，也避免在行驶空间充足时无故刹停。仅输出要求的 JSON。")
    return "\n".join(lines)


def parse_llm_xy(text, ego):
    """Parse {"xy": [[x,y] x6]} from LLM text. Returns (xy6, error_reason)."""
    if not text:
        return None, "empty_content"
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        s = s.rsplit("```", 1)[0].strip()
    start = s.find("{")
    end = s.rfind("}")
    if start < 0 or end <= start:
        return None, "no_json_object"
    try:
        obj = json.loads(s[start:end + 1])
    except Exception as e:
        return None, f"json_decode_error:{type(e).__name__}"
    xy = obj.get("xy") if isinstance(obj, dict) else None
    if not isinstance(xy, list) or len(xy) != 6:
        return None, "xy_not_6_points"
    clean = []
    for p in xy:
        if not isinstance(p, (list, tuple)) or len(p) != 2:
            return None, "point_not_pair"
        try:
            x, y = float(p[0]), float(p[1])
        except Exception:
            return None, "point_not_numeric"
        if not (math.isfinite(x) and math.isfinite(y)) or abs(x) > 120.0 or abs(y) > 120.0:
            return None, "point_out_of_bounds"
        clean.append([x, y])
    prev = [0.0, 0.0]
    for p in clean:
        if math.hypot(p[0] - prev[0], p[1] - prev[1]) > 45.0:
            return None, "segment_too_large"
        prev = p
    return clean, None


def cv_local_xy6(ego):
    z = ego[-1]
    vx, vy = z[3], z[4]
    # local velocity in current ego frame (heading z[2])
    h = z[2]
    c, s = math.cos(h), math.sin(h)
    vlon = vx * c + vy * s
    vlat = -vx * s + vy * c
    return [[(i + 1) * 0.5 * vlon, (i + 1) * 0.5 * vlat] for i in range(6)]
