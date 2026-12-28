"""Load public input pack and referee pack for Tactics-Drive-Bench."""
import gzip
import json
import math
from pathlib import Path
from .geometry import polyline_metrics, interpolate_polyline, project_polyline
from .metrics import mission_progress
from .stabilize import Traffic

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACK = ROOT / "benchmarks" / "hurong-30-v2026.1228"


class BenchPack:
    """Self-contained local benchmark directory (public model inputs + local referee)."""

    def __init__(self, root=None):
        self.root = Path(root or DEFAULT_PACK)
        self.manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        self.scenes = list(self.manifest["scenes"])
        self.admission = self.manifest["admission"]
        self._inputs = {}
        self._referee = {}
        self._s_list = {}
        self._road_unions = {}

    def scene_input(self, k):
        if k not in self._inputs:
            self._inputs[k] = json.loads((self.root / "inputs" / f"{k}.json").read_text(encoding="utf-8"))
        return self._inputs[k]

    def referee(self, k):
        if k not in self._referee:
            with gzip.open(self.root / "referee" / f"{k}.json.gz", "rt", encoding="utf-8") as f:
                self._referee[k] = json.load(f)
        return self._referee[k]

    def guide(self, k):
        return self.scene_input(k)["guide"]

    def road_union(self, k):
        """Return seam-closed road polygons for v2 packs, or None for legacy corridor packs."""
        site = self.scene_input(k)["mission"]["map_id"]
        if site not in self._road_unions:
            rbp = self.root / "road_boundaries" / f"{site}.json"
            self._road_unions[site] = json.loads(rbp.read_text(encoding="utf-8"))["polygons"] if rbp.exists() else None
        return self._road_unions[site]

    def boundary_tolerance_m(self):
        return float(self.manifest.get("boundary_tolerance_m", 0.05))

    def s_list(self, k):
        if k not in self._s_list:
            self._s_list[k] = polyline_metrics(self.guide(k))
        return self._s_list[k]

    def guide_point(self, k, s):
        s_list, _ = self.s_list(k)
        return interpolate_polyline(self.guide(k), s, s_list)

    def guide_arc(self, k, x, y):
        s_list, _ = self.s_list(k)
        return project_polyline(x, y, self.guide(k), s_list)[0]

    def eligible_scenes(self, cohort="all"):
        """cohort: 'all' | 'permitted' | 'core' (legacy hurong-19) | 'medium_jitter'."""
        out = []
        for k in self.scenes:
            a = self.admission[k]
            if cohort == "permitted" and not a["permitted"]:
                continue
            if cohort == "core" and a["eligibility"] != "paired":
                continue
            if cohort == "medium_jitter" and float(a.get("d2p_p95_m", 999.0)) > 0.40:
                continue
            out.append(k)
        return out


def make_observation(pack, k, hist, bg, filtered_values, t):
    """Model-visible observation. hist has len == t + 10 (global 7-tuples)."""
    inp = pack.scene_input(k)
    mission = inp["mission"]
    ego_id = str(inp["ego_id"])
    cur = hist[-1]
    near = []
    frame_now = bg[t + 9]
    for vid, z in frame_now.items():
        if str(vid) == ego_id:
            continue
        near.append((math.hypot(z[0] - cur[0], z[1] - cur[1]), str(vid)))
    near.sort()
    ids = [vid for d, vid in near if d <= 50.0][:16]
    states = [list(x) for x in hist[9:]]
    prog = mission_progress(states, mission)
    actors = {}
    for vid in ids:
        seq = [filtered_values[idx].get(vid) for idx in range(t, t + 10)]
        actors[vid] = [list(q) if q is not None else None for q in seq]
    s_now = pack.guide_arc(k, cur[0], cur[1])
    _, length = pack.s_list(k)
    route = []
    s = s_now
    end_s = min(length, s_now + 50.0)
    while s <= end_s + 1e-6:
        pt, _ = pack.guide_point(k, s)
        route.append([pt[0], pt[1]])
        s += 2.0
    command = mission["maneuver"]
    action = "FOLLOW_EXIT_ROAD" if prog["phase"] in ("leaving", "complete") else command
    return dict(
        t_s=t / 10.0,
        step=t,
        scene_id=k,
        ego=[list(x) for x in hist[-10:]],
        neighbors=actors,
        mission=mission,
        nav=dict(
            phase=prog["phase"],
            command=command,
            action=action,
            target_road=mission["goal_road_id"],
            local_route=route,
            arc_m=s_now,
            remaining_to_map_end_m=length - s_now,
        ),
        corridor_half_width_m=3.5,
        guide=pack.guide(k),
    )


def neighbor_history_frames(pack, k, hist, bg, filtered_values, t):
    """Return 10-frame actor dicts H matching v0.2.1 run.py frame() (for C2/H checks)."""
    ego_id = str(pack.scene_input(k)["ego_id"])
    inp = pack.scene_input(k)
    cur = hist[-1]
    near = []
    for vid, z in bg[t + 9].items():
        if str(vid) == ego_id:
            continue
        near.append((math.hypot(z[0] - cur[0], z[1] - cur[1]), str(vid)))
    near.sort()
    ids = [vid for d, vid in near if d <= 50.0][:16]
    H = []
    for j, z in enumerate(hist[-10:]):
        fr = {ego_id: list(z)}
        for vid in ids:
            q = filtered_values[t + j].get(vid)
            if q is not None:
                fr[vid] = list(q)
        H.append(fr)
    return H
