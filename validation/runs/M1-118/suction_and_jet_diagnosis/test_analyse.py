#!/usr/bin/env python3
"""Unit tests for R26/A97 offline suction & jet_032 diagnosis (validation/runs/M1-118/suction_and_jet_diagnosis/analyse.py)."""
from __future__ import annotations

import json
import math
import pathlib
import sys
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyse  # noqa: E402


class TestSuctionAndJetDiagnosis(unittest.TestCase):
    def test_angle_at_ramp_and_steady(self) -> None:
        omega = 286.3038
        ramp = 0.010
        ang0, om0, al0 = analyse.angle_at(0.0, omega, ramp)
        self.assertEqual((ang0, om0, al0), (0.0, 0.0, 0.0))

        ang_mid, om_mid, al_mid = analyse.angle_at(0.005, omega, ramp)
        self.assertAlmostEqual(om_mid, 0.5 * omega, places=10)
        self.assertAlmostEqual(al_mid, omega / ramp, places=8)
        self.assertAlmostEqual(ang_mid, 0.5 * omega * 0.005**2 / ramp, places=12)

        ang_end, om_end, al_end = analyse.angle_at(0.050, omega, ramp)
        self.assertAlmostEqual(om_end, omega, places=10)
        self.assertEqual(al_end, 0.0)
        self.assertAlmostEqual(ang_end, 0.5 * omega * ramp + omega * (0.050 - ramp), places=12)

    def test_involute_gear_symmetry_and_wallmap_identities(self) -> None:
        gear = analyse.InvoluteGearGeom()
        wmap = analyse.GearSectorWallMap(gear, dp=0.001, h_ratio=1.5)

        # 24-fold rotational symmetry & mirror symmetry across z=0
        r_test = 0.055
        pts = np.array([
            [r_test * math.cos(0.03), r_test * math.sin(0.03), 0.004],
            [r_test * math.cos(0.03 + gear.pitch), r_test * math.sin(0.03 + gear.pitch), -0.004],
        ])
        ws = wmap.query(pts)
        self.assertAlmostEqual(ws["S"][0], ws["S"][1], places=6)
        self.assertAlmostEqual(ws["L"][0], ws["L"][1], places=6)
        self.assertAlmostEqual(ws["d"][0], ws["d"][1], places=6)

        # Trace(K) == L everywhere on active points
        trace_k = ws["K"][:, 0] + ws["K"][:, 3] + ws["K"][:, 5]
        np.testing.assert_allclose(trace_k, ws["L"], rtol=1e-5, atol=1e-6)

        # Flat web (r < rf - reach) matches exact_flat_wall_S at z = hl + 0.5 dp
        z_probe = gear.hl + 0.0005
        ws_web = wmap.query(np.array([[0.01, 0.0, z_probe]]))
        s_exact = float(analyse.exact_flat_wall_S(0.0005, 0.0015))
        self.assertAlmostEqual(float(ws_web["S"][0]), s_exact, delta=0.015)

    def test_vfac_candidates_ring_ratchet_and_separation(self) -> None:
        # PR #345 vnear=0.75 has 1.0 ratchet asymmetry at d=0.50 dp
        v_pos = float(analyse.eval_vfac_candidate("pr345_vnear075", np.array([0.50]), np.array([0.02]), 100.0)[0])
        v_neg = float(analyse.eval_vfac_candidate("pr345_vnear075", np.array([0.50]), np.array([-0.02]), 100.0)[0])
        self.assertAlmostEqual(abs(v_pos - v_neg), 1.0, places=9)

        # C2c has ZERO ratchet asymmetry for |u_in| <= 0.0025 * c0, vfac=1 at jet equilibrium (0.50 dp, 0.03 m/s),
        # and vfac=2 for splash rim impact (0.50 dp, 0.40 m/s, c0=100) and deep penetration (0.0 dp)
        for cname in ("c1a_sym_ramp_035", "c2a_sym035_gate0020", "c2c_sym030_gate0025"):
            vp = float(analyse.eval_vfac_candidate(cname, np.array([0.50]), np.array([0.02]), 100.0)[0])
            vn = float(analyse.eval_vfac_candidate(cname, np.array([0.50]), np.array([-0.02]), 100.0)[0])
            self.assertAlmostEqual(vp, vn, places=9)

        v_jet_eq = float(analyse.eval_vfac_candidate("c2c_sym030_gate0025", np.array([0.50]), np.array([0.03]), 50.0)[0])
        v_splash_imp = float(analyse.eval_vfac_candidate("c2c_sym030_gate0025", np.array([0.50]), np.array([0.40]), 100.0)[0])
        v_wall = float(analyse.eval_vfac_candidate("c2c_sym030_gate0025", np.array([0.0]), np.array([0.0]), 50.0)[0])
        self.assertAlmostEqual(v_jet_eq, 1.0, places=9)
        self.assertAlmostEqual(v_splash_imp, 2.0, places=9)
        self.assertAlmostEqual(v_wall, 2.0, places=9)

    def test_summary_json_no_absolute_worktree_paths(self) -> None:
        summary_path = HERE / analyse.SUMMARY_FILENAME
        if not summary_path.is_file():
            self.skipTest("summary.json not generated yet")
        txt = summary_path.read_text(encoding="utf-8")
        self.assertNotIn("/work/particlesimulation-m1-118", txt)
        data = json.loads(txt)
        self.assertIn("raw_sha256_spot_checks", data)
        self.assertIn("part_a_toothed_wheel_suction_and_central", data)
        self.assertIn("part_b_jet_032_cure_design", data)


if __name__ == "__main__":
    unittest.main()
