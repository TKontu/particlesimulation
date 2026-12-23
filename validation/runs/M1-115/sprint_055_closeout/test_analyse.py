#!/usr/bin/env python3
"""Unit tests for M1-115 R26/A112 sprint_055_closeout/analyse.py (no GPU required)."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # type: ignore  # noqa: E402


class TestSprint055CloseoutAnalyse(unittest.TestCase):
    def test_verdict_hierarchy(self) -> None:
        self.assertEqual(analyse.compute_verdict(True, True, True, True), "pass_sprint_055")
        self.assertEqual(analyse.compute_verdict(True, True, False, False), "pass_sprint_055")
        self.assertEqual(analyse.compute_verdict(False, False, True, True), "pass_sprint_055_with_foundation_cures")
        self.assertEqual(analyse.compute_verdict(True, False, True, True), "pass_sprint_055_with_foundation_cures")
        self.assertEqual(analyse.compute_verdict(False, False, True, False), "failed")
        self.assertEqual(analyse.compute_verdict(False, False, False, True), "failed")

    def test_evaluate_full_set_stage2a_and_stage2b(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            cases = [
                {"case": "rest_4mm", "status": "done", "checks": {f"c{i}": {"word": "passes"} for i in range(32)}},
                {"case": "ring_2mm", "status": "done", "checks": {f"r{i}": {"word": "passes"} for i in range(3)}},
                {"case": "tank_h40", "status": "done", "checks": {
                    "fastest_mm_s": {"word": "passes, was failing", "value": 2.9},
                    "worst_pressure_error_pct": {"word": "passes", "value": 0.65},
                    "none_lost": {"word": "passes", "value": True},
                }},
                {"case": "film_roll", "status": "stopped", "why": "stopped at 0.77 s", "checks": {}},
                {"case": "film_thin", "status": "done", "checks": {}},
            ]
            (d / "result.json").write_text(json.dumps({"cases": cases, "options": {"asked": {"cfl": 0.41}}}))
            res_2b = analyse.evaluate_full_set(d, 38, True)
            self.assertTrue(res_2b["passed"])
            self.assertEqual(res_2b["passing_checks"], 38)
            self.assertEqual(res_2b["ring_2mm_passes"], "3/3")
            self.assertEqual(res_2b["tank_h40_passes"], "3/3")
            self.assertAlmostEqual(res_2b["film_stop_times_s"]["film_roll"], 0.77)
            self.assertAlmostEqual(res_2b["film_stop_times_s"]["film_thin"], 1.25)

            # ring_2mm cannot be told must fail gate
            cases[1]["checks"]["r0"]["word"] = "cannot be told"
            (d / "result.json").write_text(json.dumps({"cases": cases}))
            res_bad_ring = analyse.evaluate_full_set(d, 37, False)
            self.assertFalse(res_bad_ring["passed"])
            self.assertFalse(res_bad_ring["checks"]["ring_2mm_3_of_3"])

    def test_evaluate_film_case(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            # Refused (no record.json)
            (d / "run.log").write_text("error: InvalidDomain\n")
            r_ref = analyse.evaluate_film_case("film_roll", d)
            self.assertEqual(r_ref["status"], "refused")
            self.assertFalse(r_ref["passed"])

            # Stopped after baseline 0.43 s -> PASS
            (d / "record.json").write_text(json.dumps({"couette": {"film": {"stopped": "stopped at 0.65 s"}}}))
            r_ok = analyse.evaluate_film_case("film_roll", d)
            self.assertTrue(r_ok["passed"])
            self.assertAlmostEqual(r_ok["stop_time_s"], 0.65)

            # Stopped before baseline 0.79 s for film_thin -> FAIL
            r_early = analyse.evaluate_film_case("film_thin", d)
            self.assertFalse(r_early["passed"])

            # Completed full 1.25 s -> PASS
            (d / "record.json").write_text(json.dumps({"couette": {"film": {"stopped": None}}}))
            r_done = analyse.evaluate_film_case("film_thin", d)
            self.assertTrue(r_done["passed"])
            self.assertEqual(r_done["stop_time_s"], 1.25)

    def test_render_table_and_summary_deterministic(self) -> None:
        fake = {
            "assignment": "R26/A112",
            "note": analyse.NOTE,
            "canonical_raw_dir": analyse.CANONICAL_RAW_DIR,
            "verdict": "failed",
            "plain_winner": None,
            "stage1": {},
            "stage2_base_A": {"status": "missing"},
            "stage2a": {"candidate": None, "mixed_2mm": {"status": "skipped", "passed": False}, "full_set": {"status": "skipped", "passed": False}},
            "stage2b": {"candidate": "C_041_M3+cures", "mixed_2mm": {"status": "missing", "passed": False}, "full_set": {"status": "missing", "passed": False}},
            "raw_sha256": {},
        }
        self.assertEqual(analyse.render_table_md(fake), analyse.render_table_md(fake))
        self.assertEqual(analyse.render_summary_md(fake), analyse.render_summary_md(fake))


if __name__ == "__main__":
    unittest.main()
