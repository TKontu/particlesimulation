#!/usr/bin/env python3
"""Tests for the M1-115 Tier-1 Step 2 host rounding and cell-occupancy study.

LLM-built (R26/A84), not expert-reviewed. Host CPU only; zero GPU usage.
"""
import json
import math
import pathlib
import sys
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import host_study as hs  # noqa: E402


class TestDyadicCell(unittest.TestCase):
    def test_exact_f32_and_zero_ulp_offsets(self):
        for threshold in [0.006136363636363637, 0.012272702481592583, 0.007670451560084953, 1e-4, 0.31415926]:
            cell, k, e = hs.dyadic_cell_f32(threshold)
            self.assertGreaterEqual(cell, threshold)
            self.assertLessEqual(cell / threshold - 1.0, 2.0 ** -(hs.DYADIC_MANTISSA_BITS - 1) + 1e-12)
            self.assertEqual(cell, math.ldexp(float(k), e))
            self.assertEqual(float(np.float32(cell)), cell)
            c32 = np.float32(cell)
            for dcx in (-1, 0, 1):
                self.assertEqual(float(np.float32(dcx) * c32), float(dcx) * cell)
            for cx in (0, 1, 130, 1024, 16383):
                self.assertEqual(float(np.float32(cx) * c32), float(cx) * cell)

    def test_rejects_invalid_threshold(self):
        for bad in (0.0, -1.0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                hs.dyadic_cell_f32(bad)


class TestSyntheticParity(unittest.TestCase):
    def test_two_particle_exact_formulas(self):
        """Cross-check host_study.cpp against a pure-Python pair evaluation."""
        lib = hs.load_lib()
        dp = 0.002
        h = 1.5 * dp
        rho0 = 885.0
        c0 = 100.0
        dt = 6.818181818181818e-6
        threshold = 2.0 * h + 2.0 * 0.1 * c0 * dt
        cell, _, _ = hs.dyadic_cell_f32(threshold)

        # Two particles across a cell boundary: particle 0 in cell 0, particle 1 in cell 1.
        x = np.array([cell - 0.0007, cell + 0.0009], dtype=np.float64)
        y = np.array([0.002, 0.0025], dtype=np.float64)
        z = np.array([0.003, 0.0028], dtype=np.float64)
        vx = np.array([1.2, -0.8], dtype=np.float64)
        vy = np.array([-0.5, 0.4], dtype=np.float64)
        vz = np.array([0.1, -0.2], dtype=np.float64)
        rho = np.array([885.2, 884.7], dtype=np.float64)

        params = hs.StudyParams(
            h=h, alpha=hs.wendland_alpha(h), dp=dp, mass=rho0 * dp ** 3,
            rho0=rho0, c0=c0, mu=0.103545,
            gx=0.0, gy=-9.81, gz=0.0,
            delta=0.1, pfloor=-100000.0,
            dt=dt, shift_coef=2.0, w_dp=hs.wendland_w(dp, h),
            surf_lo=hs.SHIFT_SURFACE_LO, surf_hi=hs.SHIFT_SURFACE_HI,
            max_shift=hs.SHIFT_MAX_FRACTION * dp,
            ox=0.0, oy=0.0, oz=0.0, cell=cell,
            nx=4, ny=4, nz=4,
            limiter=1, visc_form=0, pfloor_on=1,
        )
        res = hs.run_case(lib, x, y, z, vx, vy, vz, rho, params)
        self.assertEqual(res["neighbours_step_start"]["total_pairs_ref"], 2)
        self.assertEqual(res["neighbours_step_start"]["missed_pairs"], 0)
        self.assertEqual(res["neighbours_step_start"]["extra_pairs"], 0)
        self.assertLess(res["neighbours_step_start"]["max_dr_over_dp"], 1e-6)
        self.assertLess(res["acceleration"]["rel_max"], 1e-5)
        self.assertLess(res["density_rate_step_start"]["rel_max"], 1e-5)
        self.assertLess(res["density_rate_post_kick"]["rel_max"], 1e-5)
        self.assertEqual(res["cell_occupancy"]["nonempty_cells"], 2)
        self.assertEqual(res["cell_occupancy"]["max"], 1)

    def test_post_drift_zero_missed_at_max_speed(self):
        """Two particles drifting toward each other at 0.095*c0 must stay in step-start 27-cell stencil."""
        lib = hs.load_lib()
        dp = 0.002
        h = 1.5 * dp
        rho0 = 885.0
        c0 = 100.0
        dt = 6.818181818181818e-6
        threshold = 2.0 * h + 2.0 * 0.1 * c0 * dt
        cell, _, _ = hs.dyadic_cell_f32(threshold)

        # Separated by 2h + 0.00010 m at step start (> 2h), closing at 2 * 9.5 m/s * dt = 0.0001295 m -> inside 2h after drift!
        sep = 2.0 * h + 0.00010
        x = np.array([cell - 0.5 * sep, cell + 0.5 * sep], dtype=np.float64)
        y = np.array([0.003, 0.003], dtype=np.float64)
        z = np.array([0.003, 0.003], dtype=np.float64)
        vx = np.array([9.5, -9.5], dtype=np.float64)
        vy = np.array([0.0, 0.0], dtype=np.float64)
        vz = np.array([0.0, 0.0], dtype=np.float64)
        rho = np.array([rho0, rho0], dtype=np.float64)

        params = hs.StudyParams(
            h=h, alpha=hs.wendland_alpha(h), dp=dp, mass=rho0 * dp ** 3,
            rho0=rho0, c0=c0, mu=0.103545,
            gx=0.0, gy=0.0, gz=0.0,
            delta=0.0, pfloor=-100000.0,
            dt=dt, shift_coef=2.0, w_dp=hs.wendland_w(dp, h),
            surf_lo=hs.SHIFT_SURFACE_LO, surf_hi=hs.SHIFT_SURFACE_HI,
            max_shift=hs.SHIFT_MAX_FRACTION * dp,
            ox=0.0, oy=0.0, oz=0.0, cell=cell,
            nx=4, ny=4, nz=4,
            limiter=1, visc_form=0, pfloor_on=1,
        )
        res = hs.run_case(lib, x, y, z, vx, vy, vz, rho, params)
        self.assertEqual(res["neighbours_step_start"]["total_pairs_ref"], 0)
        self.assertEqual(res["neighbours_post_drift_step_start_cells"]["total_pairs_ref"], 2)
        self.assertEqual(res["neighbours_post_drift_step_start_cells"]["missed_pairs"], 0)
        self.assertEqual(res["neighbours_post_drift_step_start_cells"]["extra_pairs"], 0)

    def test_coordinate_invariance_at_1m_and_10m(self):
        """Lattice rounding error stays invariant whether tank sits at 0 m, +1 m (fixed origin), or +10 m (shifted origin)."""
        lib = hs.load_lib()
        for shift_m, shift_orig in ((0.0, False), (1.0, False), (10.0, True)):
            x, y, z, vx, vy, vz, rho, interior, params, _ = hs.build_tank_h40(
                shift_m=shift_m, hydrostatic=False, shift_origin=shift_orig, uniform_pressure_pa=981.0
            )
            res = hs.run_case(lib, x, y, z, vx, vy, vz, rho, params, interior_mask=interior, col_height_m=0.10)
            self.assertLess(res["neighbours_step_start"]["max_dr_over_dp"], 1e-6)
            self.assertLess(res["interior_lattice"]["equiv_p_err_dp_pa"], 1e-3)
            self.assertEqual(res["interior_lattice"]["max_drho_diff_kg_m3_s"], 0.0)


class TestHostSummaryArtifact(unittest.TestCase):
    def test_summary_json_complete_and_within_bounds(self):
        summary_path = HERE / "host_summary.json"
        self.assertTrue(summary_path.exists(), "host_summary.json must exist")
        data = json.loads(summary_path.read_text())
        cases = data["cases"]
        expected = [
            "mixed_2mm",
            "rest_4mm",
            "tank_h40_hydro_origin",
            "tank_h40_hydro_plus1m_fixed_origin",
            "tank_h40_hydro_plus1m_shifted_origin",
            "tank_h40_uniform_p981_origin",
            "tank_h40_uniform_p981_plus1m_fixed_origin",
        ]
        for name in expected:
            self.assertIn(name, cases, f"missing case {name}")
            c = cases[name]
            for section in (
                "neighbours_step_start",
                "neighbours_post_drift_step_start_cells",
                "acceleration",
                "density_rate_step_start",
                "density_rate_post_kick",
                "shift_post_drift",
                "cell_occupancy",
                "meta",
            ):
                self.assertIn(section, c, f"{name} missing {section}")
            self.assertLess(c["neighbours_step_start"]["max_dr_over_dp"], 1e-6)
            self.assertGreater(c["cell_occupancy"]["nonempty_cells"], 0)
            self.assertGreaterEqual(c["cell_occupancy"]["frac_le_64"], 1.0)

        # Mixed oil specific checks
        m = cases["mixed_2mm"]
        self.assertEqual(m["meta"]["active_particles"], 342965)
        self.assertLess(m["acceleration"]["rel_p99"], 1e-5)
        self.assertLess(m["density_rate_post_kick"]["rel_p99"], 1e-5)
        self.assertGreater(m["cell_occupancy"]["frac_le_32"], 0.95)
        self.assertLess(m["shift_post_drift"]["abs_max_dp"], 0.001)

        # Tank origin vs +1m shifted-origin parity
        t0 = cases["tank_h40_hydro_origin"]
        t1s = cases["tank_h40_hydro_plus1m_shifted_origin"]
        self.assertEqual(t0["acceleration"]["abs_max_m_s2"], t1s["acceleration"]["abs_max_m_s2"])
        self.assertEqual(t0["interior_lattice"]["max_a_diff_m_s2"], t1s["interior_lattice"]["max_a_diff_m_s2"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
