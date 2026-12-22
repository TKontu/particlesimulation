#!/usr/bin/env python3
"""Unit tests & determinism checks for validation/runs/M1-118/jet_c2c_diagnosis/analyse.py (R26/A103)."""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyse  # noqa: E402


class TestJetC2cDiagnosis(unittest.TestCase):
    def test_s_lat_vs_s_cont_offset_at_half_dp(self) -> None:
        """Exact discrete s_lat must sit ~0.015 below continuum S_wall at d = 0.5 dp."""
        dp = 0.005
        h = 1.5 * dp
        sl = float(analyse.exact_flat_wall_s_lat(0.5 * dp, dp, h))
        sc = float(analyse.exact_flat_wall_S(0.5 * dp, h))
        self.assertAlmostEqual(sc, 0.26513, places=4)
        self.assertAlmostEqual(sl, 0.25028, places=4)
        self.assertLess(sl - sc, -0.014)
        self.assertGreater(sl - sc, -0.016)

    def test_eval_vfac_law_symmetry_and_gate(self) -> None:
        """C2c has zero ratchet asymmetry below mach_cut and hits 2.0 above mach_cut inside vnear."""
        d = np.array([0.0, 0.15, 0.50, 0.50, 0.50, 0.80])
        ma = np.array([0.0, 0.0, 2e-4, -2e-4, 3e-3, 5e-3])
        vf = analyse.eval_vfac_law(d, ma, ramp_dp=0.30, vnear_dp=0.75, mach_cut=0.0025)
        self.assertAlmostEqual(float(vf[0]), 2.0, places=6)
        self.assertAlmostEqual(float(vf[1]), 1.5, places=6)
        self.assertAlmostEqual(float(vf[2]), float(vf[3]), places=6)
        self.assertAlmostEqual(float(vf[2]), 1.0, places=6)
        self.assertAlmostEqual(float(vf[4]), 2.0, places=6)
        self.assertAlmostEqual(float(vf[5]), 1.0, places=6)

    def test_summary_structure_and_no_worktree_paths(self) -> None:
        """Committed summary.json (if present) has all 3 puzzles, ranked cures, SHA-256s, and zero worktree paths."""
        sp = HERE / analyse.SUMMARY_FILENAME
        if not sp.exists():
            self.skipTest("summary.json not yet generated")
        text = sp.read_text(encoding="utf-8")
        self.assertNotIn("/work/particlesimulation-m1-118", text)
        data = json.loads(text)
        for key in (
            "raw_sha256_spot_checks",
            "puzzle_1_jet_sawtooth",
            "puzzle_2_splash_and_jet_guards",
            "puzzle_3_ring_2mm_drag",
            "ranked_next_cures",
        ):
            self.assertIn(key, data)
        self.assertGreaterEqual(len(data["raw_sha256_spot_checks"]), 10)
        self.assertEqual(len(data["ranked_next_cures"]), 3)
        # Verify key quantitative findings
        p1 = data["puzzle_1_jet_sawtooth"]
        self.assertGreater(p1["jet_states_ksum_comparison"]["c1_jet_032_pre_reset_0248"]["zones"]["L1_wing"]["ksum_lat_below_095_pct"], 30.0)
        self.assertLess(p1["probe_step_7300_to_7301_jump"]["wing_delta_mean_pa"], -400.0)
        p2 = data["puzzle_2_splash_and_jet_guards"]
        self.assertLess(p2["splash_c2c_guard_share_of_torque_jump_pct"], 2.0)
        self.assertGreater(p2["splash_4mm_comparison"]["pr356_c2c"]["band_030_075_slip_fraction_pct"], 80.0)
        p3 = data["puzzle_3_ring_2mm_drag"]
        self.assertGreater(p3["analytic_error_reduction_pct"], 30.0)

    def test_determinism_byte_identical_rerun(self) -> None:
        """Running analyse.py twice into separate temp dirs produces byte-identical summary.json."""
        if not analyse.DATA_C2C.exists():
            self.skipTest("Archived raw data not present on this host")
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            for td in (td1, td2):
                subprocess.run(
                    [sys.executable, str(HERE / "analyse.py"), "--out-dir", td],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            b1 = (pathlib.Path(td1) / analyse.SUMMARY_FILENAME).read_bytes()
            b2 = (pathlib.Path(td2) / analyse.SUMMARY_FILENAME).read_bytes()
            self.assertEqual(hashlib.sha256(b1).hexdigest(), hashlib.sha256(b2).hexdigest())
            self.assertEqual(b1, b2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
