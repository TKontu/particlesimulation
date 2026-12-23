#!/usr/bin/env python3
"""Unit tests for M1-115 R26/A111 sprint_full_set/analyse.py (no GPU required)."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # type: ignore  # noqa: E402


class TestSprintFullSetAnalyse(unittest.TestCase):
    def test_verdict_pass_sprint_055(self) -> None:
        p2 = {"C_041_M3": {"passed": True}, "C_041_M2": {"passed": True}}
        s1b = {"C_041_M3": {"passed": True}}
        s2 = {"status": "done", "passed": True}
        verdict, sel = analyse.compute_verdict(True, True, p2, s1b, s2)
        self.assertEqual((verdict, sel), ("pass_sprint_055", "C_041_M3"))

    def test_verdict_pass_2c1_only_when_stage2_fails(self) -> None:
        p2 = {"C_041_M3": {"passed": True}}
        s1b = {"C_041_M3": {"passed": True}}
        s2 = {"status": "done", "passed": False}
        verdict, sel = analyse.compute_verdict(True, True, p2, s1b, s2)
        self.assertEqual((verdict, sel), ("pass_2c1_only", "C_041_M3"))

    def test_verdict_failed_when_2c1_fails(self) -> None:
        p2 = {"C_041_M3": {"passed": True}}
        s1b = {"C_041_M3": {"passed": True}}
        s2 = {"status": "done", "passed": True}
        verdict, sel = analyse.compute_verdict(False, True, p2, s1b, s2)
        self.assertEqual((verdict, sel), ("failed", None))

    def test_stage2_full_set_evaluation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            (out / "full_set").mkdir()
            cases = [
                {
                    "case": "rest_4mm",
                    "status": "done",
                    "checks": {f"c{i}": {"word": "passes"} for i in range(37)},
                },
                {
                    "case": "film_roll",
                    "status": "stopped",
                    "why": "stopped at 0.77 s",
                    "checks": {},
                },
                {
                    "case": "film_thin",
                    "status": "stopped",
                    "why": "stopped at 1.10 s",
                    "checks": {},
                },
                {
                    "case": "jet_032",
                    "status": "done",
                    "checks": {"force_over_momentum_flux": {"word": "fails, known and worse", "value": 1.601, "limit": {"range": [0.95, 1.05]}}},
                },
            ]
            (out / "full_set/result.json").write_text(json.dumps({"cases": cases, "options": {"asked": {"cfl": 0.41}}}))
            res = analyse.evaluate_stage2_full_set(out, "C_041_M3")
            self.assertTrue(res["passed"])
            self.assertEqual(res["passing_checks"], 37)
            self.assertEqual(len(res["fails_new"]), 0)
            self.assertEqual(len(res["fails_known_and_worse"]), 1)
            self.assertEqual(len(res["early_stops"]), 0)
            self.assertAlmostEqual(res["film_stop_times_s"]["film_roll"], 0.77)

            # Film stopping earlier than baseline 0.43 s must fail
            cases[1]["why"] = "stopped at 0.25 s"
            (out / "full_set/result.json").write_text(json.dumps({"cases": cases}))
            res_early = analyse.evaluate_stage2_full_set(out, "C_041_M3")
            self.assertFalse(res_early["passed"])
            self.assertEqual(len(res_early["early_stops"]), 1)

    def test_tank_order_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "result.json").write_text(json.dumps({
                "order_seed": 2,
                "fastest_at_end_m_s": 0.0052,
                "pressure_samples": [{"relative_error": 0.011}, {"relative_error": -0.015}],
                "wall_map_guard": {"uses": 0},
                "particles": 16000,
                "inside_tank": 16000,
                "stopped": None,
            }))
            r = analyse.evaluate_tank_order(d)
            self.assertTrue(r["passed"])
            self.assertAlmostEqual(r["end_fastest_mm_s"], 5.2)
            self.assertAlmostEqual(r["max_pressure_error_pct"], 1.5)

    def test_render_table_and_summary_deterministic(self) -> None:
        fake = {
            "assignment": "R26/A111",
            "note": analyse.NOTE,
            "canonical_raw_dir": analyse.CANONICAL_RAW_DIR,
            "verdict": "pass_2c1_only",
            "selected_candidate": None,
            "stage1a_part1": {"status": "incomplete", "passed": False, "runs": {}},
            "stage1a_part2": {},
            "stage1b": {},
            "stage2_full_set": {"status": "missing", "passed": False},
            "raw_sha256": {},
        }
        self.assertEqual(analyse.render_table_md(fake), analyse.render_table_md(fake))
        self.assertEqual(analyse.render_summary_md(fake), analyse.render_summary_md(fake))


if __name__ == "__main__":
    unittest.main()
