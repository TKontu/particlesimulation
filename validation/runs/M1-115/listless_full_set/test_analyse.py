#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-115/listless_full_set/analyse.py (R26/A91)."""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # noqa: E402


def good_rep(psps=16.5e6, gpu_h=0.84, torque=0.11936):
    return {
        "status": "done",
        "psps": psps,
        "m_psps": psps / 1e6,
        "gpu_h_per_sim_s": gpu_h,
        "simulated_s": 0.0136,
        "loop_s": gpu_h * 3600.0 * 0.0136,
        "steps": 1996,
        "peak_memory_mib": 1058.0,
        "clock": {"mhz": 1500.0, "enough": True},
        "torque_nm": torque,
        "torque_rel_diff_pct": 100.0 * (torque - 0.11936) / 0.11936,
        "runaways": 1,
        "neighbour_lists": {"layout": "listless_float4", "entries": 0},
        "validity_problems": [],
        "accuracy_problems": [],
    }


def good_full():
    return {
        "cases": [
            {"case": "rest_4mm", "status": "done", "word": "passes", "checks": {"sump_scatter_pa": {"word": "passes", "value": 69.1, "unit": "Pa", "limit": {"below": 100}, "accepted": 69.26}}},
            {"case": "blob_flight", "status": "done", "word": "fails, known", "checks": {"worst_place_off_spacings": {"word": "fails, known", "value": 1.68, "unit": "dp", "limit": {"at_most": 1}, "accepted": None}}},
            {"case": "dam_5mm", "status": "done", "word": "cannot be told", "checks": {"area_peak_mb": {"word": "cannot be told", "why": "inside the limit, but one draw never passes it: run 2 more", "value": 100.0, "unit": "mb", "limit": {"range": [75.06, 130.98]}, "accepted": None}}},
            {"case": "film_roll", "status": "stopped", "word": "stopped", "why": "speed guard at 0.43 s", "checks": {}},
        ]
    }


class TestAnalyse(unittest.TestCase):
    def test_pass_decision_0033(self):
        res = analyse.evaluate({"R1": good_rep(16.5e6, 0.84), "R2": good_rep(16.6e6, 0.835)}, good_full())
        self.assertEqual(res["verdict"], "pass_decision_0033")
        self.assertEqual(res["exit_code"], 0)
        self.assertAlmostEqual(res["mean_gpu_h_per_sim_s"], 0.8375, 4)
        self.assertEqual(res["full_set_summary"]["cannot_be_told_single_draw_dam"], 1)

    def test_fail_speed_above_1_15(self):
        res = analyse.evaluate({"R1": good_rep(11.0e6, 1.26), "R2": good_rep(11.05e6, 1.25)}, good_full())
        self.assertEqual(res["verdict"], "fail_speed")
        self.assertEqual(res["exit_code"], 1)

    def test_fail_accuracy_on_new_failure(self):
        full = good_full()
        full["cases"][0]["checks"]["sump_scatter_pa"]["word"] = "fails, new"
        res = analyse.evaluate({"R1": good_rep(), "R2": good_rep()}, full)
        self.assertEqual(res["verdict"], "fail_accuracy")
        self.assertEqual(res["exit_code"], 1)

    def test_fail_accuracy_on_non_film_stop(self):
        full = good_full()
        full["cases"].append({"case": "splash_4mm", "status": "stopped", "word": "stopped", "why": "speed guard", "checks": {}})
        res = analyse.evaluate({"R1": good_rep(), "R2": good_rep()}, full)
        self.assertEqual(res["verdict"], "fail_accuracy")
        self.assertEqual(res["exit_code"], 1)

    def test_cannot_be_told_on_noisy_repeats(self):
        res = analyse.evaluate({"R1": good_rep(16.0e6, 0.86), "R2": good_rep(16.5e6, 0.83)}, good_full())
        self.assertEqual(res["verdict"], "cannot_be_told")
        self.assertEqual(res["exit_code"], 3)

    def test_format_table_smoke(self):
        reps = {"R1": good_rep(), "R2": good_rep()}
        full = good_full()
        res = analyse.evaluate(reps, full)
        md = analyse.format_table(reps, res, full)
        self.assertIn("pass_decision_0033", md)
        self.assertIn("0.8400", md)


if __name__ == "__main__":
    unittest.main()
