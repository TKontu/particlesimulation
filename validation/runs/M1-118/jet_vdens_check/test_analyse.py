#!/usr/bin/env python3
"""Unit tests for M1-118 wall_density_prescribed_velocity check (R26/A90).

LLM-built (R26/A90), not expert-reviewed. Offline only, zero GPU required.
"""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # noqa: E402


class TestJetVdensCheck(unittest.TestCase):
    def test_stage1_gate_passes_cleanly(self):
        j = {
            "status": "done",
            "force_over_momentum_flux": 1.012,
            "force_over_momentum_flux_clamped": 1.012,
            "clumps_pct": 0.4,
            "most_behind_plate_at_a_saved_time": 0,
        }
        passed, gate_open, reason = analyse.stage1_gate_passes(j)
        self.assertTrue(passed)
        self.assertTrue(gate_open)
        self.assertIn("PASSED", reason)

    def test_stage1_gate_improved_opens_stage2(self):
        j = {
            "status": "done",
            "force_over_momentum_flux": 1.09,
            "force_over_momentum_flux_clamped": 1.09,
            "clumps_pct": 0.1,
            "most_behind_plate_at_a_saved_time": 1,
        }
        passed, gate_open, reason = analyse.stage1_gate_passes(j)
        self.assertFalse(passed)
        self.assertTrue(gate_open)
        self.assertIn("IMPROVED", reason)

    def test_stage1_gate_fails_on_force_or_leak_or_clumps(self):
        base = {
            "status": "done",
            "force_over_momentum_flux": 1.01,
            "force_over_momentum_flux_clamped": 1.01,
            "clumps_pct": 0.2,
            "most_behind_plate_at_a_saved_time": 0,
        }
        # Force outside +-0.15
        bad_f = {**base, "force_over_momentum_flux": 1.25, "force_over_momentum_flux_clamped": 1.25}
        self.assertEqual(analyse.stage1_gate_passes(bad_f)[:2], (False, False))
        # Leak > 4
        bad_leak = {**base, "most_behind_plate_at_a_saved_time": 5}
        self.assertEqual(analyse.stage1_gate_passes(bad_leak)[:2], (False, False))
        # Clumps >= 5.0
        bad_clumps = {**base, "clumps_pct": 5.0}
        self.assertEqual(analyse.stage1_gate_passes(bad_clumps)[:2], (False, False))
        # Stopped run
        stopped = {**base, "status": "stopped", "why": "timed out"}
        self.assertEqual(analyse.stage1_gate_passes(stopped)[:2], (False, False))

    def test_overall_verdict_matrix(self):
        self.assertEqual(analyse.compute_overall_verdict(True, True, True, True), "pass")
        self.assertEqual(analyse.compute_overall_verdict(True, True, True, False), "partial_stage1_pass_regression_shift")
        self.assertEqual(analyse.compute_overall_verdict(False, True, True, True), "partial_stage1_improved")
        self.assertEqual(analyse.compute_overall_verdict(False, False, False, True), "stage1_failed")

    def test_evaluate_stage2_splash_parity_and_limits(self):
        s = analyse.small_run.load_set()
        accepted = analyse.small_run.accepted_record()
        spec = s["cases"]["splash_4mm"]
        good_vals = {
            "sump_scatter_pa": 94.0,
            "runaways": 0,
            "torque_nm": 0.1460,  # +0.9% vs 0.1447
            "late_bath_spread_pct": 0.01,
            "put_back_pct": 0.090,  # +0.0057 pp vs 0.0843
            "ledger_closes": True,
            "program_checks": True,
        }
        ok, checks = analyse.evaluate_stage2_regression("splash_4mm", good_vals, spec, accepted)
        self.assertTrue(ok)
        self.assertTrue(checks["parity_torque_pct"]["passed"])
        self.assertTrue(checks["parity_put_back_pp"]["passed"])

        # Torque shift > 5% fails parity even while inside [0.1, 0.2]
        shifted_tq = {**good_vals, "torque_nm": 0.160}  # +10.6%
        ok2, checks2 = analyse.evaluate_stage2_regression("splash_4mm", shifted_tq, spec, accepted)
        self.assertFalse(ok2)
        self.assertTrue(checks2["torque_nm"]["passed"])
        self.assertFalse(checks2["parity_torque_pct"]["passed"])

        # put_back_pct shift > 0.1 pp fails parity
        shifted_pb = {**good_vals, "put_back_pct": 0.19}
        ok3, checks3 = analyse.evaluate_stage2_regression("splash_4mm", shifted_pb, spec, accepted)
        self.assertFalse(ok3)
        self.assertFalse(checks3["parity_put_back_pp"]["passed"])

    def test_build_case_configs_flags(self):
        s = analyse.small_run.load_set()
        cfgs = analyse.build_case_configs(s)
        self.assertIn("jet_vdens_locked", cfgs)
        self.assertIn("jet_vdens_reset_off", cfgs)
        self.assertIn("jet_vdens_listless", cfgs)
        for name in analyse.STAGE2_ORDER:
            self.assertIn(name, cfgs)

        w_locked = cfgs["jet_vdens_locked"][1]["dam_break"]["wcsph"]
        self.assertTrue(w_locked["wall_density_prescribed_velocity"])
        self.assertEqual(w_locked["density_reset_interval_steps"], 100)
        self.assertTrue(w_locked["density_reset_two_sided"])

        w_off = cfgs["jet_vdens_reset_off"][1]["dam_break"]["wcsph"]
        self.assertTrue(w_off["wall_density_prescribed_velocity"])
        self.assertEqual(w_off["density_reset_interval_steps"], 0)
        self.assertFalse(w_off["density_reset_two_sided"])

        w_listless = cfgs["jet_vdens_listless"][1]["dam_break"]["wcsph"]
        self.assertTrue(w_listless["wall_density_prescribed_velocity"])
        self.assertTrue(w_listless["listless_float4"])
        self.assertTrue(w_listless["wall_map_reach_test"])
        self.assertTrue(w_listless["shift_single_precision"])

    def test_format_table_md_deterministic(self):
        fake = {
            "verdict": "pass",
            "code_revision": "0c3b7ef",
            "raw_dir": "/tmp/fake",
            "stage1": {
                "jet_locked_baseline": {"status": "done", "force_over_momentum_flux_clamped": 1.5997, "force_over_momentum_flux_signed": 1.3232, "std_t_F": 0.8116, "neg_probe_fraction": 0.291, "lost_momentum_over_flux": 0.9995, "wall_map_F_p": 0.997, "phi_G_core": 0.7545, "first_layer_s_tot": 0.8809, "clumps_pct": 0.0, "most_behind_plate_at_a_saved_time": 0, "guard_uses": 0},
                "jet_vdens_locked": {"status": "done", "force_over_momentum_flux_clamped": 1.005, "force_over_momentum_flux_signed": 1.004, "std_t_F": 0.005, "neg_probe_fraction": 0.01, "lost_momentum_over_flux": 1.000, "wall_map_F_p": 0.998, "phi_G_core": 0.99, "first_layer_s_tot": 0.995, "clumps_pct": 0.0, "most_behind_plate_at_a_saved_time": 0, "guard_uses": 0},
                "jet_vdens_reset_off": {"status": "missing"},
                "jet_vdens_listless": {"status": "missing"},
            },
            "stage2": {"ran": False, "why": "test"},
        }
        t1 = analyse.format_table_md(fake)
        t2 = analyse.format_table_md(fake)
        self.assertEqual(t1, t2)
        self.assertIn("`pass`", t1)
        self.assertIn("1.0050", t1)

    def test_collect_raw_digests_sorted(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "cases").mkdir()
            (p / "cases" / "b.json").write_text("{}\n")
            (p / "cases" / "a.json").write_text("{}\n")
            (p / "jet_vdens_locked").mkdir()
            (p / "jet_vdens_locked" / "record.json").write_text("{}\n")
            d = analyse.collect_raw_digests(p)
            self.assertEqual(list(d.keys()), ["cases/a.json", "cases/b.json", "jet_vdens_locked/record.json"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
