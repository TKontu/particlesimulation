#!/usr/bin/env python3
"""Unit tests for M1-115 R26/A114 listless_slim_f32 analyse.py (no GPU required)."""
from __future__ import annotations

import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # type: ignore  # noqa: E402

SAMPLE_PTXAS_OK = """=== listless_slim.ptx ===
ptxas info    : Compiling entry function 'ps_listless_shift_map_slim_f32_pz' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 48 registers, used 0 barriers, 2208 bytes smem, 544 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_shift_map_slim_f32_np' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 48 registers, used 0 barriers, 2208 bytes smem, 544 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_rates_nodrho_slim_f32_gen_pz' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 55 registers, used 0 barriers, 4320 bytes smem, 560 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_rates_nodrho_slim_f32_gen_np' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 55 registers, used 0 barriers, 4320 bytes smem, 560 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 48 registers, used 0 barriers, 4320 bytes smem, 560 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_rates_nodrho_slim_f32_m_v1_t0_np' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 48 registers, used 0 barriers, 4320 bytes smem, 560 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 48 registers, used 0 barriers, 4320 bytes smem, 560 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_rates_nodrho_slim_f32_m_v0_t0_np' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 48 registers, used 0 barriers, 4320 bytes smem, 560 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_density_rate_slim_f32_delta1_pz' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 40 registers, used 0 barriers, 4320 bytes smem, 496 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_density_rate_slim_f32_delta1_np' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 40 registers, used 0 barriers, 4320 bytes smem, 496 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_density_rate_slim_f32_delta0_pz' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 40 registers, used 0 barriers, 4320 bytes smem, 496 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_density_rate_slim_f32_delta0_np' for 'sm_86'
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 40 registers, used 0 barriers, 4320 bytes smem, 496 bytes cmem[0]
"""


class TestAnalyse(unittest.TestCase):
    def test_ptxas_parser_passes_zero_spill_and_targets(self) -> None:
        r = analyse.parse_ptxas_log(SAMPLE_PTXAS_OK)
        self.assertTrue(r["all_zero_spill"])
        self.assertTrue(r["density_rate_le_44"])
        self.assertTrue(r["hot_rates_le_48"])
        self.assertTrue(r["shift_le_48"])
        self.assertTrue(r["reg_targets_ok"])
        self.assertTrue(r["passed"])
        self.assertEqual(r["modules"]["listless_slim.ptx"]["ps_listless_density_rate_slim_f32_delta0_np"]["registers"], 40)

    def test_ptxas_parser_rejects_spill(self) -> None:
        bad = SAMPLE_PTXAS_OK.replace("0 bytes stack frame, 0 bytes spill stores", "8 bytes stack frame, 8 bytes spill stores", 1)
        r = analyse.parse_ptxas_log(bad)
        self.assertFalse(r["all_zero_spill"])
        self.assertFalse(r["passed"])

    def test_ptxas_parser_rejects_density_rate_over_44(self) -> None:
        bad = SAMPLE_PTXAS_OK.replace("Used 40 registers", "Used 46 registers", 1)
        r = analyse.parse_ptxas_log(bad)
        self.assertFalse(r["density_rate_le_44"])
        self.assertFalse(r["passed"])

    def test_ptxas_parser_rejects_hot_rates_over_48(self) -> None:
        bad = SAMPLE_PTXAS_OK.replace("Used 48 registers", "Used 52 registers", 3)
        r = analyse.parse_ptxas_log(bad)
        self.assertFalse(r["hot_rates_le_48"])
        self.assertFalse(r["passed"])

    def test_verdict_logic(self) -> None:
        self.assertEqual(analyse.compute_verdict(True, True, True, True), "pass_lane2")
        self.assertEqual(analyse.compute_verdict(True, True, False, True), "pass_gain_over_030")
        self.assertEqual(analyse.compute_verdict(False, True, True, True), "failed")
        self.assertEqual(analyse.compute_verdict(True, False, True, True), "failed")
        self.assertEqual(analyse.compute_verdict(True, True, True, False), "failed")


if __name__ == "__main__":
    unittest.main()
