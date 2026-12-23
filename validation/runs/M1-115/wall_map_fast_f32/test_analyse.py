#!/usr/bin/env python3
"""Unit tests for M1-115 R26/A113 wall_map_fast_f32 analyse.py (no GPU required)."""
from __future__ import annotations

import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # type: ignore  # noqa: E402

SAMPLE_PTXAS_OK = """=== wall_map_fast.ptx ===
ptxas info    : Compiling entry function 'ps_wall_map_guard_multi_f32' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 30 registers, used 0 barriers, 1856 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_wall_map_project_shift_and_apply_multi_f32' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 40 registers, used 0 barriers, 1888 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_wall_map_sums_multi_f32' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 40 registers, used 0 barriers, 1840 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_wall_map_drho_multi_f32_noclamp' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 39 registers, used 0 barriers, 1896 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_wall_map_rates_multi_f32_000' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 48 registers, used 0 barriers, 2064 bytes cmem[0]
"""


class TestAnalyse(unittest.TestCase):
    def test_ptxas_parser_passes_zero_spill_and_targets(self) -> None:
        r = analyse.parse_ptxas_log(SAMPLE_PTXAS_OK)
        self.assertTrue(r["all_zero_spill"])
        self.assertTrue(r["reg_targets_ok"])
        self.assertTrue(r["passed"])
        self.assertEqual(r["modules"]["wall_map_fast.ptx"]["ps_wall_map_guard_multi_f32"]["registers"], 30)

    def test_ptxas_parser_rejects_spill(self) -> None:
        bad = SAMPLE_PTXAS_OK.replace("0 bytes stack frame, 0 bytes spill stores", "8 bytes stack frame, 8 bytes spill stores", 1)
        r = analyse.parse_ptxas_log(bad)
        self.assertFalse(r["all_zero_spill"])
        self.assertFalse(r["passed"])

    def test_ptxas_parser_rejects_register_overrun(self) -> None:
        bad = SAMPLE_PTXAS_OK.replace("Used 48 registers", "Used 56 registers")
        r = analyse.parse_ptxas_log(bad)
        self.assertFalse(r["reg_targets_ok"])
        self.assertFalse(r["passed"])

    def test_verdict_logic(self) -> None:
        self.assertEqual(analyse.compute_verdict(True, True, True), "pass_lane1")
        self.assertEqual(analyse.compute_verdict(False, True, True), "failed")
        self.assertEqual(analyse.compute_verdict(True, False, True), "failed")
        self.assertEqual(analyse.compute_verdict(True, True, False), "failed")


if __name__ == "__main__":
    unittest.main()
