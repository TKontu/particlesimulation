#!/usr/bin/env python3
"""Offline unit tests for M1-118 blob_flight_cause/analyse.py.

LLM-built (R26/A85), not expert-reviewed.
"""

import json
import math
import pathlib
import struct
import sys
import tempfile
import unittest

import numpy as np

THIS_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR))
import analyse


class TestBlobFlightCause(unittest.TestCase):
    def test_read_state_synthetic(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "state_0000.bin"
            rows = np.array(
                [
                    [0.1, 0.6, 0.0025, 2.0, -0.5, 0.0, 12.5],
                    [0.105, 0.6, 0.0025, 2.0, -0.5, 0.0, -8.25],
                ],
                dtype="<f4",
            )
            p.write_bytes(struct.pack("<dd", 2.0, 0.015) + rows.tobytes())
            t, arr = analyse.read_state(p)
            self.assertAlmostEqual(t, 0.015, places=12)
            self.assertEqual(arr.shape, (2, 7))
            np.testing.assert_allclose(arr, rows.astype(np.float64), rtol=0, atol=1e-7)

    def test_displacement_decomposition_synthetic(self):
        # 2 particles, 3 times, periodic z with deep=0.05 m, dp=0.005 m
        dp = 0.005
        deep = 0.05
        times = np.array([0.0, 0.1, 0.2])
        # Particle 0 moves by +1 dp via constant relative velocity +0.025 m/s in x, and +0.5 dp non-advective shift in y
        # Particle 1 moves by -1 dp via velocity -0.025 m/s in x, and -0.5 dp shift in y; also wraps z across deep
        s0 = np.array(
            [
                [0.100, 0.600, 0.002, 2.025, 0.0, 0.0, 0.0],
                [0.105, 0.600, 0.048, 1.975, 0.0, 0.0, 0.0],
            ]
        )
        s1 = np.array(
            [
                [0.3025, 0.60125, 0.002, 2.025, 0.0, 0.0, 0.0],
                [0.3025, 0.59875, 0.001, 1.975, 0.0, 0.0, 0.0],  # dz = +0.003 wrapped across 0.05
            ]
        )
        s2 = np.array(
            [
                [0.5050, 0.6025, 0.002, 2.025, 0.0, 0.0, 0.0],
                [0.5000, 0.5975, 0.004, 1.975, 0.0, 0.0, 0.0],  # dz = +0.003 more -> +0.006 total
            ]
        )
        pos, vel, _pres = analyse.unwrap_trajectory([s0, s1, s2], deep)
        dec = analyse.decompose_displacements(times, pos, vel, dp)
        # Particle 0 at t=0.2s: total dx = +1.0 dp, vel dx = +1.0 dp, shift dx = 0.0 dp
        self.assertAlmostEqual(dec["total_disp_dp"][-1, 0, 0], 1.0, places=12)
        self.assertAlmostEqual(dec["vel_disp_dp"][-1, 0, 0], 1.0, places=12)
        self.assertAlmostEqual(dec["shift_disp_dp"][-1, 0, 0], 0.0, places=12)
        # Particle 0 at t=0.2s: total dy = +0.5 dp, vel dy = 0.0 dp, shift dy = +0.5 dp
        self.assertAlmostEqual(dec["total_disp_dp"][-1, 0, 1], 0.5, places=12)
        self.assertAlmostEqual(dec["vel_disp_dp"][-1, 0, 1], 0.0, places=12)
        self.assertAlmostEqual(dec["shift_disp_dp"][-1, 0, 1], 0.5, places=12)
        # Periodic z unwrapped cleanly: particle 1 moved +0.006 m = +1.2 dp, COM moved +0.6 dp -> rel = +0.6 dp
        self.assertAlmostEqual(dec["total_disp_dp"][-1, 1, 2], 0.6, places=12)

    def test_step0_rigid_block_formulas(self):
        rp = analyse.DEFAULT_DATA_DIR / "full_set_options/control/blob_flight/record.json"
        if not rp.is_file():
            self.skipTest("archived blob_flight record not present")
        rec = json.loads(rp.read_text())
        step0 = analyse.evaluate_step0_block(rec["case"], rec["dam_break"]["derived"]["dt_s"])

        # Interior (d_edge >= 2) has exact lattice ksum = 1, zero shift, zero drho
        z = step0["identically_zero_at_step0"]
        self.assertLess(z["interior_ksum_d_edge_ge_2_max_err"], 1e-12)
        self.assertLess(z["interior_shift_d_edge_ge_2_max_dp"], 1e-12)
        self.assertLess(z["interior_dp_d_edge_ge_2_max_pa"], 1e-12)

        # Layer 1 (subsurface) has Gamma > 0.90 (SHIFT_SURFACE_HI) and large outward shift
        sh = step0["shift_summary_step0"]
        self.assertGreater(sh["layer1_gamma_face"], analyse.SHIFT_SURFACE_HI)
        self.assertGreater(sh["layer1_gamma_corner"], analyse.SHIFT_SURFACE_HI)
        self.assertLess(sh["layer0_gamma_face"], analyse.SHIFT_SURFACE_HI)
        self.assertAlmostEqual(sh["layer0_face_shift_dp"], 0.0, places=12)
        self.assertAlmostEqual(sh["layer1_face_shift_dp"], 2.893e-3, places=5)
        self.assertAlmostEqual(sh["layer1_corner_shift_dp"], 4.086e-3, places=5)
        # Symmetric block has zero net shift at step 0
        for ax in range(3):
            self.assertAlmostEqual(sh["sum_shift_all_columns_dp"][ax], 0.0, places=12)

        # Hydrostatic-bias density rate is equal and opposite on bottom vs top face
        hb = step0["hydrostatic_bias_summary_step0"]
        self.assertGreater(hb["bottom_face_dp_total_pa_per_step"], 10.0)
        self.assertAlmostEqual(
            hb["bottom_face_dp_total_pa_per_step"],
            -hb["top_face_dp_total_pa_per_step"],
            places=10,
        )

    def test_exact_agreement_with_judges_flight_and_bit_identity(self):
        rp = analyse.DEFAULT_DATA_DIR / "full_set_options/control/blob_flight/record.json"
        if not rp.is_file():
            self.skipTest("archived blob_flight record not present")
        with tempfile.TemporaryDirectory() as td:
            summary = analyse.run_analysis(analyse.DEFAULT_DATA_DIR, pathlib.Path(td), render_slices=False)
            self.assertTrue(summary["archived_bit_identity"]["control_vs_full_states_identical"])
            self.assertTrue(summary["archived_bit_identity"]["control_vs_central_without_states_identical"])
            self.assertLess(summary["judge_reproduction"]["morris"]["max_abs_diff"], 1e-12)
            self.assertLess(summary["judge_reproduction"]["monaghan_central"]["max_abs_diff"], 1e-12)
            self.assertAlmostEqual(
                summary["runs"]["morris"]["headline"]["worst_place_off_spacings"], 1.684564, places=5
            )
            self.assertAlmostEqual(
                summary["runs"]["morris"]["headline"]["centre_off_parabola_spacings"], 0.064873, places=5
            )
            self.assertAlmostEqual(
                summary["runs"]["monaghan_central"]["headline"]["worst_place_off_spacings"], 1.511920, places=5
            )
            self.assertAlmostEqual(
                summary["runs"]["monaghan_central"]["headline"]["centre_off_parabola_spacings"], 0.064203, places=5
            )
            # Relative path hygiene
            self.assertEqual(summary["meta"]["slices_figure"], "slices_blob_flight.png")
            raw_json = (pathlib.Path(td) / "summary.json").read_text()
            self.assertNotIn("/work/", raw_json)


if __name__ == "__main__":
    unittest.main()
