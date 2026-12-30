import math
import unittest
from pathlib import Path

from tactics_bench.geometry import obb_corners, obb_distance, obb_overlap, project_polyline, obb_in_corridor, poly_in_road_union
from tactics_bench.metrics import rating, compute_series, mission_progress
from tactics_bench.scoring import compute_cost_usd, pareto_frontier, competition_frontier
from tactics_bench.pack import BenchPack
from tactics_bench.arena import track_c2

ROOT = Path(__file__).resolve().parents[1]


class TestGeometryAndMetrics(unittest.TestCase):
    def test_obb_distance_and_overlap(self):
        a = obb_corners(0, 0, 0, 4.0, 2.0)   # x in [-2,2], y in [-1,1]
        b = obb_corners(6, 0, 0, 4.0, 2.0)   # x in [4,8], gap 2.0 m
        self.assertFalse(obb_overlap(a, b))
        self.assertAlmostEqual(obb_distance(a, b), 2.0, places=6)
        c = obb_corners(3.5, 0, 0, 4.0, 2.0)  # overlapping
        self.assertTrue(obb_overlap(a, c))
        self.assertEqual(obb_distance(a, c), 0.0)

    def test_corridor_and_projection(self):
        line = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0)]
        self.assertTrue(obb_in_corridor(obb_corners(5, 2.0, 0, 2.0, 1.0), line, 3.5))
        self.assertFalse(obb_in_corridor(obb_corners(5, 4.0, 0, 2.0, 1.0), line, 3.5))
        s, d = project_polyline(7.0, 2.0, line)
        self.assertAlmostEqual(s, 7.0, places=6)
        self.assertAlmostEqual(d, 2.0, places=6)
        road = [dict(
            outer=[(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)],
            holes=[[(8.0, 8.0), (12.0, 8.0), (12.0, 12.0), (8.0, 12.0)]],
        )]
        self.assertTrue(poly_in_road_union(obb_corners(4, 4, 0, 2, 1), road, tol=0.05))
        self.assertFalse(poly_in_road_union(obb_corners(10, 10, 0, 2, 1), road, tol=0.05))
        self.assertFalse(poly_in_road_union(obb_corners(22, 10, 0, 2, 1), road, tol=0.05))

    def test_cls_zeroing_and_weights(self):
        n = 31
        series = dict(hit=[False] * n, off=[False] * n, arc=list(range(n)), clear=[5.0] * n,
                      ttc=[10.0] * n, v=[10.0] * n, a=[0.0] * n, j=[0.0] * n)
        log_s = dict(arc=list(range(n)))
        r = rating(series, log_s, 0, 30)
        # delta=30, logged=30 -> prog=45, gap=35, comfort=20 -> 100
        self.assertAlmostEqual(r["cls"], 100.0, places=9)
        series["hit"][15] = True
        self.assertEqual(rating(series, log_s, 0, 30)["cls"], 0.0)

    def test_cost_and_pareto(self):
        usage = dict(prompt_tokens=1_000_000, cached_tokens=200_000, completion_tokens=500_000)
        pricing = dict(input_per_million=2.0, cached_input_per_million=0.5, output_per_million=10.0)
        # 0.8M * 2 + 0.2M * 0.5 + 0.5M * 10 = 1.6 + 0.1 + 5 = 6.7
        self.assertAlmostEqual(compute_cost_usd(usage, pricing), 6.7, places=9)
        pts = [
            dict(id="a", cost_usd=1, cls=50),   # frontier
            dict(id="b", cost_usd=2, cls=70),   # frontier
            dict(id="c", cost_usd=3, cls=65),   # dominated by b
            dict(id="d", cost_usd=5, cls=80),   # frontier
        ]
        front, line = pareto_frontier(pts)
        self.assertEqual([p["id"] for p in front], ["a", "b", "d"])
        self.assertEqual(line, [[1, 50], [2, 70], [5, 80]])

    def test_pareto_preserves_ties_at_zero_cost(self):
        points = [dict(id=i, cost_usd=c, cls=s) for i, (c, s) in enumerate([
            (0, 8), (0, 10), (0, 10), (1, 10), (2, 15), (2, 15), (1, None),
        ])]
        front, line = pareto_frontier(points)
        self.assertEqual([p["id"] for p in front], [1, 2, 4, 5])
        self.assertEqual(line, [[0, 10], [2, 15]])

    def test_competition_excludes_references_and_incomplete_runs(self):
        def entry(name, score, cost=0, kind="rule", eligible=True, status="verified"):
            return dict(run_id=name, model=dict(kind=kind), cost=dict(total_usd=cost),
                        cohorts=dict(permitted=dict(cls=score)),
                        verification=dict(status=status, leaderboard_eligible=eligible))

        entries = [
            entry("reference", 100, kind="human_log"),
            entry("partial", 90, eligible=False), entry("preview", 80, status="unverified"),
            entry("local", 20), entry("other", 10), entry("cloud", 30, cost=3, kind="llm_api"),
        ]
        entries[-1]["cohort_cost_usd"] = {"permitted": 2}
        front, line = competition_frontier(entries)
        self.assertEqual([p["run_id"] for p in front], ["local", "cloud"])
        self.assertEqual(line, [[0, 20], [2, 30]])
        self.assertEqual(competition_frontier(entries, cohort="missing"), ([], []))


class TestPackAndExecutor(unittest.TestCase):
    def test_pack_admission_and_input_isolation(self):
        pack = BenchPack()
        self.assertEqual(pack.manifest["track"], "hurong-20s-v2026.1228")
        self.assertEqual(len(pack.scenes), 30)
        self.assertEqual(len(pack.eligible_scenes("permitted")), 30)
        for k in pack.scenes:
            inp = pack.scene_input(k)
            self.assertNotIn("background", inp)
            self.assertNotIn("background_corners", inp)
            self.assertNotIn("logged", inp)
            self.assertEqual(len(inp["history"]), 10)
            self.assertIsNotNone(pack.road_union(k))

    def test_c2_track_deterministic_and_reference_entry(self):
        pack = BenchPack()
        k = pack.eligible_scenes("permitted")[0]
        hist = [list(z) for z in pack.referee(k)["history"]]
        xy = [[hist[-1][0] + i * 0.2, hist[-1][1]] for i in range(1, 31)]
        s1, _ = track_c2(hist, xy)
        s2, _ = track_c2(hist, xy)
        self.assertEqual(s1, s2)
        self.assertEqual(len(s1), 5)


if __name__ == "__main__":
    unittest.main()
