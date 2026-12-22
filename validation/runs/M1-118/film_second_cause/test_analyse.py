#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-118/film_second_cause/analyse.py (R26/A93)."""
from __future__ import annotations

import math
import pathlib
import sys
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import analyse as mod


class TestFilmSecondCauseAnalyse(unittest.TestCase):
    def test_film_start_particle_count_matches_archived(self) -> None:
        pos, vel = mod.make_film_start(0.004, 0.04, 0.80)
        self.assertEqual(len(pos), 768)
        self.assertEqual(vel.shape, (768, 3))
        r = np.hypot(pos[:, 0], pos[:, 1])
        self.assertTrue(np.allclose(r, mod.FILM_R + 0.002, atol=1e-12))

    def test_cyl_wall_table_monotonic_and_positive(self) -> None:
        tab = mod.cyl_wall_table(1.5 * 0.004, mod.FILM_R, n_d=81)
        # S, G_r, L, T_rr, T_tt, K_rr, K_tt at d = 0.5 dp (index ~ 13) must be positive
        # and vanish at d = 2h (last index)
        self.assertGreater(tab[0, 0], 0.4)
        self.assertGreater(tab[13, 1], 0.0)
        self.assertGreater(tab[13, 2], 0.0)
        self.assertGreater(tab[13, 4], 0.0)
        self.assertGreater(tab[13, 5], 0.0)
        self.assertAlmostEqual(tab[-1, 0], 0.0, places=10)
        self.assertAlmostEqual(tab[-1, 2], 0.0, places=10)
        # Trace of K equals L (K_rr + K_tt + K_zz == L)
        for idx in (0, 10, 20, 40):
            self.assertAlmostEqual(tab[idx, 7] + tab[idx, 8] + tab[idx, 9], tab[idx, 2], delta=1e-3 * tab[idx, 2] + 1e-12)

    def test_stokes_rt_dispersion_relation(self) -> None:
        rt = mod.stokes_rt_analysis()
        self.assertGreater(rt["sigma_zero"]["s_max_inv_s"], 1.5)
        self.assertLess(rt["sigma_zero"]["s_max_inv_s"], 2.5)
        self.assertGreater(rt["sigma_zero"]["amp_1p25s"], 8.0)
        self.assertLess(rt["sigma_fva3_oil"]["s_max_inv_s"], rt["sigma_zero"]["s_max_inv_s"])

    def test_fast_wheel_spec_matches_fzg_g_ranges(self) -> None:
        spec = mod.design_fast_wheel_spec()
        op11 = spec["operating_points"]["fast_wheel_op11"]
        op03 = spec["operating_points"]["fast_wheel_op03"]
        self.assertGreaterEqual(op11["centrifugal_g"], 490.0)
        self.assertLessEqual(op11["centrifugal_g"], 780.0)
        self.assertGreaterEqual(op03["centrifugal_g"], 9.0)
        self.assertLessEqual(op03["centrifugal_g"], 13.0)
        # Fits well within 1 GiB wall map cap and 30 min A2000 limit
        for pt in (op11, op03):
            for sp in ("2mm", "1mm"):
                self.assertLess(pt["spacings"][sp]["wall_map_gb"], 1.0)
                self.assertLess(pt["spacings"][sp]["a2000_listless_float4_min_range"][1], 30.0)

    def test_low_mach_gate_separates_still_and_shear_pairs(self) -> None:
        # Synthetic still box (|v| ~ 1e-3 m/s, c0=14) vs high-shear box (|v_rel| ~ 2 m/s, c0=80)
        g = np.mgrid[0:5, 0:5, 0:5].reshape(3, -1).T * 0.0025
        v_still = np.zeros_like(g)
        v_still[:, 0] = 5e-4 * np.sin(np.arange(len(g)))
        st_still, _ = mod.compute_pair_distributions(g, v_still, 0.0025, 14.0, 0.001, 1000.0)
        self.assertGreater(st_still["candidates"]["b2_rel_rat4_b1p0_ma2e4"]["mean_beta"], 0.99)

        v_shear = np.zeros_like(g)
        v_shear[:, 0] = 500.0 * g[:, 1]  # strong shear: dv ~ 1.25 m/s -> Ma ~ 0.015
        st_shear, _ = mod.compute_pair_distributions(g, v_shear, 0.0025, 80.0, 0.103545, 885.0)
        self.assertLess(
            st_shear["candidates"]["b2_rel_rat4_b1p0_ma2e4"]["added_p_diss_over_p_visc"],
            0.01 * st_shear["candidates"]["a89_const_0p05_all"]["added_p_diss_over_p_visc"],
        )


if __name__ == "__main__":
    unittest.main()
