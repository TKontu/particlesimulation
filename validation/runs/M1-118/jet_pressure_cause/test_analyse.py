#!/usr/bin/env python3
"""Offline unit tests for validation/runs/M1-118/jet_pressure_cause/analyse.py (R26/A87).

LLM-built (R26/A87), not expert-reviewed. Zero GPU, fast host-only checks.

Usage:
    python3 validation/runs/M1-118/jet_pressure_cause/test_analyse.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import analyse  # noqa: E402


class TestWallMapIntegrals(unittest.TestCase):
    def test_flat_wall_S_endpoints_and_symmetry(self) -> None:
        h = 0.0075
        self.assertAlmostEqual(float(analyse.exact_flat_wall_S(0.0, h)), 0.5, places=10)
        self.assertAlmostEqual(float(analyse.exact_flat_wall_S(2.0 * h, h)), 0.0, places=12)
        self.assertAlmostEqual(float(analyse.exact_flat_wall_S(3.0 * h, h)), 0.0, places=12)
        for d in (0.001, 0.004, 0.009):
            self.assertAlmostEqual(
                float(analyse.exact_flat_wall_S(d, h) + analyse.exact_flat_wall_S(-d, h)),
                1.0,
                places=10,
            )

    def test_flat_wall_Gx_is_negative_derivative_of_S_and_integrates_to_half(self) -> None:
        h = 0.0075
        dd = np.linspace(0.0, 2.0 * h, 4001)
        gx = analyse.exact_flat_wall_Gx(dd, h)
        integral_2gx = float(np.trapezoid(2.0 * gx, dd))
        self.assertAlmostEqual(integral_2gx, 1.0, places=6)
        # Finite-difference check G_x(d) == -dS_wall/dd
        eps = 1e-7
        for d in (0.001, 0.005, 0.010):
            fd = -(float(analyse.exact_flat_wall_S(d + eps, h)) - float(analyse.exact_flat_wall_S(d - eps, h))) / (2.0 * eps)
            self.assertAlmostEqual(float(analyse.exact_flat_wall_Gx(d, h)), fd, places=4)

    def test_lattice_sigma0_near_unity(self) -> None:
        dp = 0.005
        h = 1.5 * dp
        s0 = analyse.lattice_sigma0(dp, h)
        self.assertGreater(s0, 0.99)
        self.assertLess(s0, 1.01)


class TestShepardProbeKernel(unittest.TestCase):
    def test_constant_pressure_is_exact_regardless_of_sparsity(self) -> None:
        """Shepard normalization divides out occupancy/volume deficits, returning p0 exactly."""
        dp = 0.005
        h = 1.5 * dp
        rho0, c0 = 997.0, 50.0
        mass = rho0 * dp**3
        # Sparse particle cloud near probe (1.61, 2.40)
        x = np.array([1.608, 1.604, 1.601, 1.598])
        y = np.array([2.400, 2.402, 2.397, 2.401])
        p = np.full_like(x, 4500.0)
        px = np.array([1.61, 1.61])
        py = np.array([2.40, 2.90])  # second probe has no particles in support
        p_out, num, den = analyse.eval_shepard_probes(x, y, p, px, py, rho0, c0, mass, h)
        self.assertAlmostEqual(float(p_out[0]), 4500.0, places=9)
        self.assertGreater(float(den[0]), 0.0)
        self.assertEqual(float(p_out[1]), 0.0)
        self.assertEqual(float(den[1]), 0.0)

    def test_negative_clamping_bias_on_oscillating_signal(self) -> None:
        """A zero-mean wing oscillation produces positive clamping bias when clipped at 0."""
        rng = np.random.default_rng(0)
        wing = np.sin(np.linspace(0.0, 20.0 * np.pi, 2000)) * 1000.0
        signed_mean = float(wing.mean())
        clamped_mean = float(np.clip(wing, 0.0, None).mean())
        neg_frac = float((wing < 0.0).mean())
        self.assertAlmostEqual(signed_mean, 0.0, places=2)
        self.assertGreater(clamped_mean, 300.0)
        self.assertAlmostEqual(neg_frac, 0.5, places=2)
        _ = rng


class TestSummaryInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.summary_path = HERE / "summary.json"
        if not cls.summary_path.is_file():
            raise unittest.SkipTest("summary.json not generated yet")
        cls.raw_text = cls.summary_path.read_text()
        cls.summary = json.loads(cls.raw_text)

    def test_schema_attribution_and_relative_paths_only(self) -> None:
        self.assertIn("LLM-built", self.summary["note"])
        self.assertIn("not expert-reviewed", self.summary["note"])
        self.assertEqual(self.summary["assignment"], "R26/A87")
        self.assertEqual(self.summary["figure"], "slices_jet_pressure_cause.png")
        self.assertFalse(pathlib.Path(self.summary["figure"]).is_absolute())
        # Ensure zero absolute worktree paths leaked into summary.json
        self.assertNotIn("/work/", self.raw_text)

    def test_all_ten_archived_runs_present_and_reproduced(self) -> None:
        expected = {
            "jet_fall_first_run",
            "jet_locked",
            "jet_corner_push",
            "jet_density_diffusion",
            "jet_density_reset",
            "jet_dissipation_along_the_normal",
            "jet_inward_damping",
            "jet_negative_wall_pressure",
            "jet_shift_at_walls",
            "jet_tension_floor",
        }
        self.assertEqual(set(self.summary["runs"].keys()), expected)
        for name, r in self.summary["runs"].items():
            rep = r["probe_reproduction_from_states"]
            self.assertGreaterEqual(rep["states_checked"], 10, name)
            self.assertLess(rep["max_abs_diff_pa"], 0.05, f"{name} probe repro max diff too high")
            self.assertLess(rep["rms_diff_pa"], 0.01, f"{name} probe repro RMS diff too high")
            self.assertEqual(len(r["sha256"]["record.json"]), 64)
            self.assertEqual(len(r["sha256"]["record_probes.csv"]), 64)

    def test_root_cause_quantitative_invariants(self) -> None:
        locked = self.summary["runs"]["jet_locked"]
        no_reset = self.summary["runs"]["jet_density_reset"]
        inward = self.summary["runs"]["jet_inward_damping"]
        tfloor = self.summary["runs"]["jet_tension_floor"]

        # 1. Locked has ~1.323 signed, ~1.600 clamped, ~29% neg, 0% core neg, 293 Hz reset sawtooth
        lf = locked["force_over_momentum_flux"]
        self.assertAlmostEqual(lf["probe_signed_all"], 1.3232, places=3)
        self.assertAlmostEqual(lf["probe_clamped_all"], 1.5997, places=3)
        self.assertEqual(lf["core_neg_fraction"], 0.0)
        self.assertGreater(lf["wing_neg_fraction"], 0.35)
        self.assertAlmostEqual(lf["dominant_freq_hz"], 293.3, delta=2.0)

        # 2. Turning off density_reset kills the oscillation (>100x std cut) & clamping bias,
        #    while signed excess remains ~1.350 (proving wall_vdens=false is the signed-excess cause)
        nf = no_reset["force_over_momentum_flux"]
        self.assertAlmostEqual(nf["probe_signed_all"], 1.3499, places=3)
        self.assertLess(nf["clamping_bias"], 0.001)
        self.assertLess(nf["probe_signed_std_t"], 0.01)

        # 3. Tension floor pfloor=0 also kills the clamping bias (<0.01) while keeping signed ~1.342
        tf = tfloor["force_over_momentum_flux"]
        self.assertLess(tf["clamping_bias"], 0.01)
        self.assertGreater(tf["probe_signed_all"], 1.33)

        # 4. Inward damping shifts >40% of momentum flux into acoustic dissipation F_diss,
        #    dropping F_p to ~0.55 and phi_G to ~0.56 (double error cancellation)
        iw = inward["wall_map_force_balance"]
        self.assertGreater(iw["F_dissipation_over_flux"], 0.35)
        self.assertLess(iw["F_pressure_over_flux"], 0.60)
        self.assertLess(iw["phi_G_core"], 0.60)

        # 5. Conservation identity F_p_core / phi_G_core matches observed core_signed within 1%
        for rname in ("jet_locked", "jet_density_reset", "jet_inward_damping", "jet_tension_floor"):
            r = self.summary["runs"][rname]
            pred = r["wall_map_force_balance"]["predicted_core_probe_F_p_over_phi_G"]
            obs = r["force_over_momentum_flux"]["core_signed"]
            self.assertAlmostEqual(pred, obs, delta=0.01, msg=f"identity mismatch on {rname}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
