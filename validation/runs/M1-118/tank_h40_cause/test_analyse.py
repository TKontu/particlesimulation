#!/usr/bin/env python3
"""Offline unit tests for validation/runs/M1-118/tank_h40_cause/analyse.py (R26/A88).

LLM-built (R26/A88), not expert-reviewed.
"""
from __future__ import annotations

import json
import math
import pathlib
import struct
import sys
import tempfile
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # noqa: E402


class TestTankH40CauseAnalyse(unittest.TestCase):
    def test_read_state_roundtrip(self) -> None:
        arr = np.array(
            [
                [0.01, 0.02, 0.03, 0.001, -0.002, 0.003, 686.7],
                [0.04, 0.04, 0.09, 0.0, 0.0, -0.005, 98.1],
            ],
            dtype="<f4",
        )
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "state_0000.bin"
            p.write_bytes(struct.pack("<dd", float(len(arr)), 1.25) + arr.tobytes())
            t_s, got = analyse.read_state(p)
        self.assertAlmostEqual(t_s, 1.25, places=12)
        self.assertEqual(got.shape, (2, 7))
        np.testing.assert_allclose(got, arr, rtol=0, atol=0)

    def test_classify_zones_all_eight_regions(self) -> None:
        dp = analyse.DP
        pts = np.array(
            [
                [0.025, 0.025, 0.050],            # interior
                [0.025, 0.025, 0.100 - 0.5 * dp], # free_surface
                [0.5 * dp, 0.025, 0.100 - 0.5 * dp],  # fs_wall_meniscus
                [0.5 * dp, 0.025, 0.050],         # side_face
                [0.025, 0.025, 0.5 * dp],         # bottom_face
                [0.5 * dp, 0.5 * dp, 0.050],      # vertical_edge
                [0.5 * dp, 0.025, 0.5 * dp],      # bottom_edge
                [0.5 * dp, 0.5 * dp, 0.5 * dp],   # bottom_corner
            ],
            dtype=np.float64,
        )
        got = list(analyse.classify_zones(pts))
        self.assertEqual(
            got,
            [
                "interior",
                "free_surface",
                "fs_wall_meniscus",
                "side_face",
                "bottom_face",
                "vertical_edge",
                "bottom_edge",
                "bottom_corner",
            ],
        )

    def test_s_flat_and_g_flat_closed_form_vs_quadrature(self) -> None:
        xs, ws = np.polynomial.legendre.leggauss(64)
        for q in (0.0, 0.25 / 1.5, 0.5 / 1.5, 1.0 / 1.5, 1.5 / 1.5, 1.9):
            u = 0.5 * (2.0 - q) * xs + 0.5 * (2.0 + q)
            w = 0.5 * (2.0 - q) * ws
            W = (21.0 / 8.0) * ((1.0 - 0.5 * u) ** 4) * (2.0 * u + 1.0)
            s_num = float(np.sum(w * W * u * (u - q)))
            g_num = float(np.sum(w * W * u))
            self.assertAlmostEqual(analyse.s_flat_wendland(q), s_num, places=13)
            self.assertAlmostEqual(analyse.g_flat_wendland_times_h(q), g_num, places=13)
        self.assertEqual(analyse.s_flat_wendland(2.0), 0.0)
        self.assertEqual(analyse.s_flat_wendland(0.0), 0.5)

    def test_concave_vs_convex_corner_exact_normal_and_cure_gate(self) -> None:
        dp = analyse.DP
        c2_a = analyse.integrate_wall_corner([0.50 * dp, 0.51 * dp, 0.0], concave=True, dims=2)
        c2_b = analyse.integrate_wall_corner([0.51 * dp, 0.50 * dp, 0.0], concave=True, dims=2)
        c3 = analyse.integrate_wall_corner([0.50 * dp, 0.51 * dp, 0.52 * dp], concave=True, dims=3)
        x2_asym = analyse.integrate_wall_corner([0.50 * dp, 0.10 * dp, 0.0], concave=False, dims=2)
        x2_past = analyse.integrate_wall_corner([0.50 * dp, -0.10 * dp, 0.0], concave=False, dims=2)
        x3 = analyse.integrate_wall_corner([0.2887 * dp, 0.2887 * dp, 0.2887 * dp], concave=False, dims=3)

        # Concave 2-wall edge: 90-degree normal flip across x=y, ~2x nearest-axis amplification, zero on 2nd axis
        self.assertTrue(c2_a["corner_exact_normal_fires"])
        self.assertTrue(c2_b["corner_exact_normal_fires"])
        self.assertEqual(c2_a["n_exact"], [1.0, 0.0, 0.0])
        self.assertEqual(c2_b["n_exact"], [0.0, 1.0, 0.0])
        self.assertEqual(c2_a["a_wall_on_m_s2"][1], 0.0)
        self.assertEqual(c2_b["a_wall_on_m_s2"][0], 0.0)
        self.assertGreater(c2_a["nearest_axis_amplification"], 1.9)
        self.assertGreater(c2_a["delta_a_mag_m_s2"], 300.0)

        # Concave 3-wall corner: ~2.9x nearest-axis amplification, zero on 2nd & 3rd axes
        self.assertTrue(c3["corner_exact_normal_fires"])
        self.assertGreater(c3["nearest_axis_amplification"], 2.8)
        self.assertEqual(c3["a_wall_on_m_s2"][1], 0.0)
        self.assertEqual(c3["a_wall_on_m_s2"][2], 0.0)

        # Half-space inclusion theorem: S > S_flat for ALL concave, S < S_flat for ALL convex
        for probe in (c2_a, c2_b, c3):
            self.assertGreater(probe["S_over_S_flat"], 1.2)
            self.assertFalse(probe["fires_with_convex_gate"])
        for probe in (x2_asym, x2_past, x3):
            self.assertLess(probe["S_over_S_flat"], 0.6)
        self.assertTrue(x2_asym["fires_with_convex_gate"])
        self.assertTrue(x2_past["fires_with_convex_gate"])

    def test_interior_sph_budget_damping_ratio(self) -> None:
        # Synthetic 9x9x9 lattice with small random velocity perturbation at 3 mm/s scale
        rng = np.random.default_rng(42)
        dp = analyse.DP
        grid = np.mgrid[0:10, 0:10, 0:10].reshape(3, -1).T.astype(np.float64) * dp + 0.01
        vel = rng.normal(0.0, 0.002, size=grid.shape)
        pres = analyse.RHO0 * analyse.G_ACC * (analyse.TANK_H - grid[:, 2])
        b = analyse.eval_interior_sph_budget(grid, vel, pres, max_samples=200)
        self.assertGreater(b["sample_count"], 10)
        self.assertGreater(b["gamma_rfull_inv_s"], 1000.0)
        self.assertLess(b["gamma_total_limited_inv_s"], 5.0)
        self.assertGreater(b["damping_ratio_full_over_limited"], 500.0)

    def test_committed_summary_json_invariants(self) -> None:
        summary_path = HERE / "summary.json"
        self.assertTrue(summary_path.is_file(), "summary.json must exist")
        s = json.loads(summary_path.read_text())

        # Authorship & relative figure path (never absolute worktree path)
        self.assertIn("LLM-built", s["meta"]["authorship"])
        fig_rel = s["meta"]["figure_relpath"]
        self.assertEqual(fig_rel, "slices_tank_h40_cause.png")
        self.assertFalse(pathlib.Path(fig_rel).is_absolute())
        self.assertTrue((HERE / fig_rel).is_file())

        # All 19 archived runs inventoried (18 complete, 1 partial m1_099)
        self.assertEqual(s["meta"]["n_runs_archived"], 19)
        self.assertEqual(s["meta"]["n_complete"], 18)
        self.assertEqual(s["meta"]["n_partial"], 1)
        self.assertEqual(len(s["runs"]), 19)
        self.assertEqual(s["runs"]["still_water/m1_099"]["status"], "partial")
        self.assertAlmostEqual(s["runs"]["still_water/m1_099"]["t_end_s"], 1.2498, places=3)

        # Part 1 invariants
        p1 = s["part1_corner_push"]
        self.assertGreater(p1["top20_corner_edge_share_pct"], 75.0)
        self.assertTrue(p1["proposed_cure"]["blocks_all_concave_probes"])
        self.assertTrue(p1["proposed_cure"]["preserves_all_firing_convex_probes"])

        # Part 2 invariants
        p2 = s["part2_residual_motion"]
        lo, hi = p2["without_corner_push_end_range_mm_s"]
        self.assertGreater(lo, 15.0)
        self.assertLess(hi, 23.0)
        for key, row in p2["damping_shutoff_jump_at_1s"].items():
            self.assertGreater(row["jump_factor"], 2.0, f"Expected >2x RMS jump at t=1s for {key}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
