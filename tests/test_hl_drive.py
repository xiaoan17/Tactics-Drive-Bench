"""Reproducible timing and policy interface checks on synthetic data."""
import importlib.util
import json
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from tactics_bench.cli import load_policy, main


class TestLocalRun(unittest.TestCase):
    def test_optional_policy_timing(self):
        def run(pack, scene, policy, filter_traffic):
            for _ in range(2):
                self.assertEqual(policy({}), [[1, 2]])
            return [], []

        score = dict(cls=0, col=0, off=0, nc=0, no=0, ds=0, jerk=0, cmin=0,
                     ttc=0, speed=0, stop=0, completed=False)
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()), \
                patch("tactics_bench.cli.BenchPack") as mock_pack, \
                patch("tactics_bench.cli.load_policy", return_value=lambda obs: [[1, 2]]), \
                patch("tactics_bench.cli.run_closed_loop", side_effect=run), \
                patch("tactics_bench.cli.score_trajectory", return_value=score), \
                patch("tactics_bench.cli.time.perf_counter_ns", side_effect=[0, 1000000, 5000000, 8000000]):
            mock_pack.return_value.scenes = ["sample"]
            mock_pack.return_value.manifest = dict(track="hurong-20s-v2026.1228",
                admission=dict(sample=dict(permitted=True, eligibility="paired")))
            args = ["run", "--policy", "cv", "--out", tmp]
            path = Path(tmp) / "submission.json"
            main(args)
            self.assertNotIn("latency", json.loads(path.read_text()))
            main(args + ["--time-policy"])
            sub = json.loads(path.read_text())
            self.assertEqual(sub["config"]["protocol_group"], "v2026.1228_C2_combined")
            self.assertEqual(sub["latency"], dict(scope="policy_call", samples=2,
                             median_s=0.002, mean_s=0.002, p95_s=0.003))

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional NumPy planner")
    def test_planner_needs_only_causal_fields_and_returns_global_xy(self):
        plan = load_policy(Path(__file__).resolve().parents[1] / "examples/hl_drive_v14/plan.py")
        obs = dict(ego=[[100, 200 + 0.5 * i, math.pi / 2, 0, 5, 4.5, 1.9] for i in range(-9, 1)],
                   neighbors={"missing": [None] * 10}, step=0, corridor_half_width_m=3.5,
                   guide=[[100, 190], [100, 200], [100, 260]], nav={"action": "Straight Ahead"})
        xy = plan(obs)
        self.assertEqual(xy.shape, (30, 2))
        self.assertTrue(all(math.isfinite(v) for point in xy for v in point))
        self.assertAlmostEqual(xy[0, 0], 100)
        self.assertGreater(xy[-1, 1], 200)
        self.assertTrue((plan(obs) == xy).all())
