#!/usr/bin/env python3
"""Unit tests for M1-118 R26/A107 offline design analysis (Part A & Part B)."""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyse  # noqa: E402


class TestJetDecoupleDesign(unittest.TestCase):
    def test_exact_flat_wall_identities(self) -> None:
        # At d = 0, continuum 3D Wendland C2 half-space 2 * |G(0)| * dp == 1.0 exactly
        self.assertAlmostEqual(2.0 * float(analyse.exact_flat_wall_G_dimless(0.0)), 1.0, places=5)
        # Uniform lattice at d = 0.50 + k*dp has phi_G_sum ~= 1.0
        phi_g_050 = sum(2.0 * float(analyse.exact_flat_wall_G_dimless(0.50 + k)) for k in range(4))
        self.assertAlmostEqual(phi_g_050, 1.0, delta=0.002)
        # Morris L(d) strictly decreases with distance
        l0 = float(analyse.exact_flat_wall_L_dimless(0.10))
        l1 = float(analyse.exact_flat_wall_L_dimless(0.50))
        l2 = float(analyse.exact_flat_wall_L_dimless(1.50))
        self.assertGreater(l0, l1)
        self.assertGreater(l1, l2)
        self.assertEqual(float(analyse.exact_flat_wall_L_dimless(3.50)), 0.0)

    def test_barrier_zero_outside_r_bar(self) -> None:
        d_out = np.array([0.48, 0.50, 0.75, 1.0, 2.0])
        u_in = np.array([0.01, 0.01, 0.01, 0.01, 0.01])
        for mode in ("B1", "B2", "B3_B1", "B3_B2"):
            a_out = analyse.barrier_accel_dimless(d_out, u_in, mode, r_bar=0.48, k_bar=0.02, p_exp=2, beta_b=0.25)
            self.assertTrue(np.all(a_out == 0.0), f"{mode} non-zero at d >= r_bar")
            a_in = analyse.barrier_accel_dimless(np.array([0.10, 0.30]), np.array([0.005, 0.0]), mode, r_bar=0.48, k_bar=0.02, p_exp=2, beta_b=0.25)
            self.assertTrue(np.all(a_in > 0.0), f"{mode} not positive inside r_bar")
            # Approaching-only damping is zero for receding particles (u_in < 0)
            a_zero = analyse.barrier_accel_dimless(np.array([0.20]), np.array([0.0]), mode, r_bar=0.48, k_bar=0.02, p_exp=2, beta_b=0.25)
            a_rec = analyse.barrier_accel_dimless(np.array([0.20]), np.array([-0.01]), mode, r_bar=0.48, k_bar=0.02, p_exp=2, beta_b=0.25)
            self.assertAlmostEqual(float(a_zero[0]), float(a_rec[0]), places=12)

    def test_symplectic_euler_stability_bounds(self) -> None:
        s_prim = analyse.symplectic_euler_stability(0.48, 0.02, 2, 0.25)
        self.assertGreater(s_prim["dt_crit_over_dt_cfl"], 10.0)
        self.assertGreater(s_prim["u_stop_over_c0"], 0.07)
        s_fall = analyse.symplectic_euler_stability(0.45, 0.05, 3, 0.25)
        self.assertGreater(s_fall["dt_crit_over_dt_cfl"], 6.0)
        self.assertGreater(s_fall["u_stop_over_c0"], 0.09)
        # Higher k lowers critical dt margin
        s_stiff = analyse.symplectic_euler_stability(0.48, 0.10, 2, 0.0)
        s_soft = analyse.symplectic_euler_stability(0.48, 0.02, 2, 0.0)
        self.assertLess(s_stiff["dt_crit_over_dt_cfl"], s_soft["dt_crit_over_dt_cfl"])

    def test_1d_sph_impact_and_probe_accuracy(self) -> None:
        # Primary B3_B1 arrests max splash impact (u_in = 0.0125 c0) with 0 guard hits
        r_sp = analyse.run_1d_sph_impact_model(2.0e-4, 0.0125, "B3_B1", 0.48, 0.02, 2, 0.25, vfac=1.0, x0_start=0.50, n_steps=400)
        self.assertEqual(r_sp["guard_hits"], 0)
        self.assertGreater(r_sp["d_min_dp"], 0.30)
        # Primary B3_B1 preserves jet_032 Shepard probe within [0.95, 1.05] at nominal rest start
        r_jet = analyse.run_1d_sph_impact_model(analyse.JET_PSTAG_DIMLESS, 0.0030, "B3_B1", 0.48, 0.02, 2, 0.25, vfac=1.0, x0_start=0.50, n_steps=400)
        self.assertEqual(r_jet["guard_hits"], 0)
        self.assertGreaterEqual(r_jet["p_probe_over_pbg"], 0.95)
        self.assertLessEqual(r_jet["p_probe_over_pbg"], 1.05)
        # Deterministic re-run of 1D SPH model is bit-identical
        r_jet2 = analyse.run_1d_sph_impact_model(analyse.JET_PSTAG_DIMLESS, 0.0030, "B3_B1", 0.48, 0.02, 2, 0.25, vfac=1.0, x0_start=0.50, n_steps=400)
        self.assertEqual(r_jet, r_jet2)

    def test_summary_json_hygiene_and_invariants(self) -> None:
        summary_path = HERE / analyse.SUMMARY_FILENAME
        self.assertTrue(summary_path.exists(), "summary.json must exist")
        raw_text = summary_path.read_text(encoding="utf-8")
        # Zero absolute worktree paths
        self.assertNotIn("/work/particlesimulation-m1-118", raw_text)
        data = json.loads(raw_text)
        self.assertEqual(data["assignment"], "R26/A107")
        # Raw SHA-256 spot checks valid
        checks = data["raw_sha256_spot_checks"]
        self.assertGreaterEqual(len(checks), 12)
        for k, digest in checks.items():
            self.assertEqual(len(digest), 64, f"bad sha256 length for {k}")
            int(digest, 16)
        # Part B drift proof < 1e-6 across all 4 cases
        pb = data["part_b_listless_quartic_gate"]
        self.assertLess(pb["s2_recommended_optimization"]["max_abs_dbeta_all_4_cases"], 1e-6)
        for cname in ("tank_h40_ord1", "rest_edges_4mm", "splash_4mm", "mixed_2mm_B2"):
            self.assertIn(cname, pb["cases"])
            self.assertLess(pb["cases"][cname]["s1_q2_cut_sweep"]["q2_cut_1000"]["max_abs_dbeta"], 1e-6)
        # Slices PNG exists and is non-empty
        png_path = HERE / analyse.SLICE_FILENAME
        self.assertTrue(png_path.exists() and png_path.stat().st_size > 10_000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
