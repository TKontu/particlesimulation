#!/usr/bin/env python3
"""Unit tests for M1-118 central_splash_2mm case builder and analysis (R26/A98)."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyse  # noqa: E402
import build_cases  # noqa: E402


class TestCentralSplash2mm(unittest.TestCase):
    def test_build_cases_settings_and_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            manifest = build_cases.build_all(out)
            self.assertEqual(len(manifest), 4)
            ids = [m["id"] for m in manifest]
            self.assertEqual(
                ids,
                [
                    "splash_4mm_morris",
                    "splash_4mm_central",
                    "splash_2mm_morris",
                    "splash_2mm_central",
                ],
            )
            for m in manifest:
                c = json.loads(pathlib.Path(m["case_path"]).read_text(encoding="utf-8"))
                w = c["scene"]["wcsph"]
                self.assertEqual(w["density_reset_interval_steps"], 100)
                self.assertAlmostEqual(w["density_reset_relaxation"], 0.02)
                self.assertTrue(w["density_reset_two_sided"])
                self.assertTrue(w["wall_map_corner_convex_only"])
                self.assertEqual(w["reorder_every"], 1000)
                self.assertTrue(w["wall_map_reach_test"])
                self.assertTrue(w["shift_single_precision"])
                self.assertTrue(w["listless_float4"])
                self.assertFalse(w["wall_map_half"])
                if m["variant"] == "morris_locked":
                    self.assertEqual(w["viscosity_form"], "morris")
                    self.assertAlmostEqual(w["viscous_cfl"], 0.125)
                else:
                    self.assertEqual(w["viscosity_form"], "monaghan_central")
                    self.assertAlmostEqual(w["viscous_cfl"], 0.05)

    def test_spike_free_torque_filter(self) -> None:
        # 20 steady samples around 0.1414 N m plus one PR #327-style 0.385 N m guard spike
        series = []
        for i in range(20):
            t = 0.10 + 0.0025 * i
            tq = -0.385 if i == 10 else -(0.1414 + 0.0002 * ((i % 3) - 1))
            series.append([t, [0.0, 0.0, 0.0], tq, [0.0, 0.0, 0.0]])
        stats = analyse.summarize_torque_window(series, 0.10, 0.15)
        self.assertEqual(stats["samples"], 20)
        self.assertEqual(stats["spikes_excluded"], 1)
        self.assertEqual(stats["spike_free_samples"], 19)
        self.assertAlmostEqual(stats["spike_free_mean_nm"], 0.1414, places=3)
        self.assertGreater(stats["raw_mean_nm"], stats["spike_free_mean_nm"] + 0.01)

    def test_classify_verdict_all_branches(self) -> None:
        # 1. shrinks_to_missing_moment_band (pass)
        v1 = analyse.classify_verdict(True, 14.49, 5.20, 4.1)
        self.assertEqual(v1["verdict"], "shrinks_to_missing_moment_band")
        self.assertTrue(v1["pass"])

        # 2. shrinks_partially (shrinks > 2 pp, still > +8%)
        v2 = analyse.classify_verdict(True, 14.49, 9.80, 3.0)
        self.assertEqual(v2["verdict"], "shrinks_partially")
        self.assertFalse(v2["pass"])

        # 3. shrinks_partially (in band, but window oil >= 15%)
        v3 = analyse.classify_verdict(True, 14.49, 6.00, 18.0)
        self.assertEqual(v3["verdict"], "shrinks_partially")
        self.assertFalse(v3["pass"])

        # 4. persists_at_2mm (fail: shrinks < 2 pp)
        v4 = analyse.classify_verdict(True, 14.49, 13.50, 2.0)
        self.assertEqual(v4["verdict"], "persists_at_2mm")
        self.assertFalse(v4["pass"])

        # 5. stage_failed (health gate failure)
        v5 = analyse.classify_verdict(False, 14.49, 4.00, 1.0)
        self.assertEqual(v5["verdict"], "stage_failed")
        self.assertFalse(v5["pass"])

    def test_cylinder_wall_map_grid_vs_exact_consistency(self) -> None:
        wm = analyse.CylinderWallMap(dp=0.004)
        # Test at exact grid nodes (r = 0.082 m = 41*step, z = 0.004 m = 2*step)
        r_arr = np.array([0.082, 0.084], dtype=np.float64)
        z_arr = np.array([0.004, 0.004], dtype=np.float64)
        Lg, Grg, Gzg, Kttg = wm.eval_grid_arrays(r_arr, z_arr)
        Le, Gre, Gze, Ktte = wm.eval_exact_arrays(r_arr, z_arr)
        np.testing.assert_allclose(Lg, Le, rtol=1e-10, atol=1e-12)
        np.testing.assert_allclose(Grg, Gre, rtol=1e-10, atol=1e-12)
        np.testing.assert_allclose(Gzg, Gze, rtol=1e-10, atol=1e-12)
        np.testing.assert_allclose(Kttg, Ktte, rtol=1e-10, atol=1e-12)
        # Close to rim (d = 0.375 dp = 1.5 mm -> r = 0.082 m): 5 K_tt / L should exceed 1.0
        self.assertGreater(5.0 * Ktte[0] / Le[0], 1.15)

    def test_disk_geometry_per_spacing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = build_cases.build_all(pathlib.Path(tmp))
            by_id = {m["id"]: json.loads(pathlib.Path(m["case_path"]).read_text())["scene"] for m in manifest}
            c4, r4, hl4 = analyse.disk_geometry_from_case(by_id["splash_4mm_morris"])
            c2, r2, hl2 = analyse.disk_geometry_from_case(by_id["splash_2mm_morris"])
            self.assertAlmostEqual(c4[1], 0.1364, places=6)
            self.assertAlmostEqual(c2[1], 0.1384, places=6)
            self.assertAlmostEqual(r4, r2, places=6)
            self.assertAlmostEqual(hl4, hl2, places=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
