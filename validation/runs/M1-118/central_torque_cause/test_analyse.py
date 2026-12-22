#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-118/central_torque_cause/analyse.py."""

from __future__ import annotations

import math
import pathlib
import sys
import unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import analyse  # noqa: E402


class TestAnalyse(unittest.TestCase):
    def test_welch_ratio_ci_basic_and_bimodal(self) -> None:
        a = np.array([0.1414, 0.1414, 0.1445, 0.1447, 0.1413, 0.1445])
        b = np.array([0.1618, 0.1619, 0.1618, 0.1617, 0.1617, 0.1618])
        res = analyse.welch_ratio_ci(a, b)
        self.assertAlmostEqual(res["rel_pct"], (b.mean() / a.mean() - 1.0) * 100.0, places=6)
        self.assertGreater(res["ci95_low_pct"], 11.0)
        self.assertLess(res["ci95_high_pct"], 15.0)
        self.assertGreater(res["without_cv_pct"], 1.0)
        self.assertLess(res["with_cv_pct"], 0.1)

    def test_flat_wall_anisotropy_trace_and_grid_nodes(self) -> None:
        rows = analyse.compute_flat_wall_anisotropy(
            d_over_dp_list=(0.25, 0.50, 0.75, 1.00, 1.50)
        )
        by_d = {r["d_over_dp"]: r for r in rows}
        # Trace identity: 2*K_tt + K_nn == L  =>  2*(5*K_tt/L) + (5*K_nn/L) == 5.0
        for r in rows:
            trace_check = 2.0 * r["five_Ktt_over_L"] + r["five_Knn_over_L"]
            self.assertAlmostEqual(trace_check, 5.0, places=3)
        # First-layer excess in tangential friction and strong normal damping
        self.assertGreater(by_d[0.50]["five_Ktt_over_L"], 1.20)
        self.assertGreater(by_d[0.50]["five_Knn_over_L"], 2.50)
        # Monotonicity with wall distance
        self.assertGreater(by_d[0.25]["five_Ktt_over_L"], by_d[1.50]["five_Ktt_over_L"])
        self.assertLess(by_d[0.25]["five_Knn_over_L"], by_d[1.50]["five_Knn_over_L"])
        # Exact at dp/2 grid nodes (0.50 and 1.00), overestimated between nodes (0.25 and 0.75)
        self.assertAlmostEqual(by_d[0.50]["Ktt_grid_lin_over_exact"], 1.0, places=6)
        self.assertAlmostEqual(by_d[1.00]["Ktt_grid_lin_over_exact"], 1.0, places=6)
        self.assertGreater(by_d[0.75]["Ktt_grid_lin_over_exact"], by_d[0.75]["L_grid_lin_over_exact"])

    def test_cylinder_wall_map_solid_body_and_shear(self) -> None:
        wm = analyse.CylinderWallMap()
        cx, cy, cz = analyse.SPLASH_DISK_CENTRE
        R = wm.R
        omega = analyse.SPLASH_OMEGA_MAX
        # 16 particles at r = R + 0.5 dp, z = cz, moving in solid-body rotation with the disk
        angles = np.linspace(0.0, 2.0 * np.pi, 16, endpoint=False)
        r = R + 0.5 * wm.dp
        arr_solid = np.zeros((16, 7), dtype=np.float32)
        arr_solid[:, 0] = cx + r * np.cos(angles)
        arr_solid[:, 1] = cy + r * np.sin(angles)
        arr_solid[:, 2] = cz
        arr_solid[:, 3] = -omega * r * np.sin(angles)
        arr_solid[:, 4] = omega * r * np.cos(angles)
        res_solid = analyse.evaluate_viscous_torque_on_state(wm, 0.15, arr_solid, use_grid=False)
        # Central form gives identically zero torque in solid-body rotation; Morris has nonzero rot error
        self.assertAlmostEqual(res_solid["T_central"], 0.0, places=8)
        self.assertLess(res_solid["T_morris_rot"], 0.0)

        # Stationary particles (pure slip against rotating disk): central > morris at d = 0.5 dp
        arr_slip = arr_solid.copy()
        arr_slip[:, 3:5] = 0.0
        res_slip = analyse.evaluate_viscous_torque_on_state(wm, 0.15, arr_slip, use_grid=False)
        self.assertGreater(res_slip["T_central"], res_slip["T_morris"] * 1.20)

    def test_classify_film_roll_ablation_branches(self) -> None:
        # Viscosity form alone
        c1 = analyse.classify_film_roll_ablation(0.430, 0.435, 0.930, cfl_stopped=True)
        self.assertEqual(c1["verdict"], "viscosity_form_alone")
        # dt alone
        c2 = analyse.classify_film_roll_ablation(0.430, 0.910, 0.930, cfl_stopped=False)
        self.assertEqual(c2["verdict"], "dt_alone")
        # Mixed
        c3 = analyse.classify_film_roll_ablation(0.430, 0.650, 0.930, cfl_stopped=True)
        self.assertEqual(c3["verdict"], "mixed_dt_and_viscosity_form")
        self.assertGreater(c3["dt_log_delay_fraction"], 0.4)
        self.assertLess(c3["dt_log_delay_fraction"], 0.7)

    def test_flow_metrics_on_synthetic_state(self) -> None:
        cx, cy, cz = analyse.SPLASH_DISK_CENTRE
        R = analyse.SPLASH_DISK_R
        arr = np.array(
            [
                [cx + R + 0.002, cy, cz, 0.0, 2.0, 0.0, 0.0],
                [cx, cy + R + 0.002, cz, -2.0, 0.0, 0.0, 0.0],
                [0.02, 0.070, cz, 0.0, 0.0, 0.0, 0.0],
            ],
            dtype=np.float32,
        )
        m = analyse.flow_metrics_on_state(0.15, arr)
        self.assertEqual(m["near_rim"], 2)
        self.assertAlmostEqual(m["mean_vt_rim_m_s"], 2.0, places=5)
        self.assertAlmostEqual(m["bath_y_p95_mm"], 70.0, places=3)
        self.assertTrue(math.isfinite(m["wall_shear_rate_s_inv"]))


if __name__ == "__main__":
    unittest.main()
