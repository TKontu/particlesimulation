#!/usr/bin/env python3
"""Unit tests for M1-115 CUDA Kernel-Floor Sprint Lane 3 close-out analysis (R26/A115)."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import analyse  # type: ignore  # noqa: E402


def _make_ptxas_text(spill: int = 0, pair_regs: int = 61) -> str:
    blocks = []
    for ptx, fns in analyse.PRIORITY3_KERNELS.items():
        blocks.append(f"=== {ptx} ===")
        for fn in fns:
            blocks.append(f"ptxas info    : Compiling entry function '{fn}' for 'sm_86'")
            blocks.append(f"    {spill} bytes stack frame, {spill} bytes spill stores, {spill} bytes spill loads")
            blocks.append("ptxas info    : Used 38 registers, used 1 barriers, 256 bytes smem, 512 bytes cmem[0]")
        if ptx == "listless.ptx":
            for fn in analyse.LISTLESS_PAIR_KERNELS:
                blocks.append(f"ptxas info    : Compiling entry function '{fn}' for 'sm_86'")
                blocks.append("    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads")
                blocks.append(f"ptxas info    : Used {pair_regs} registers, used 0 barriers, 4096 bytes smem, 512 bytes cmem[0]")
    return "\n".join(blocks) + "\n"


def _make_full_set_json(
    passing: int = 39,
    fails_new: int = 0,
    ring_cbt: int = 0,
    tank_fail: bool = False,
    rest_edges_fail: bool = False,
    film_roll_stop: float = 0.84,
) -> dict:
    cases = [
        {
            "case": "ring_2mm",
            "status": "done",
            "checks": {
                "c1": {"word": "cannot be told" if ring_cbt else "passes", "value": 0.91},
                "c2": {"word": "passes", "value": 0},
                "c3": {"word": "passes", "value": True},
            },
        },
        {
            "case": "tank_h40",
            "status": "done",
            "checks": {
                "fastest_mm_s": {"word": "passes", "value": 2.7},
                "worst_pressure_error_pct": {"word": "fails, new" if tank_fail else "passes", "value": 2.3 if tank_fail else 0.65},
                "none_lost": {"word": "passes", "value": True},
            },
        },
        {
            "case": "rest_edges_4mm",
            "status": "done",
            "checks": {
                "sump_scatter_pa": {"word": "fails, known and worse" if rest_edges_fail else "passes, was failing", "value": 120.0 if rest_edges_fail else 55.0},
            },
        },
        {
            "case": "film_roll",
            "status": "stopped",
            "why": f"stopped at t = {film_roll_stop} s",
            "checks": {},
        },
        {
            "case": "film_thin",
            "status": "done",
            "checks": {},
        },
    ]
    already = 3 - (1 if ring_cbt else 0) + (2 if tank_fail else 3) + (0 if rest_edges_fail else 1)
    rem = max(0, passing - already)
    extra_checks = {f"p{i}": {"word": "passes", "value": 1} for i in range(rem)}
    for i in range(fails_new):
        extra_checks[f"fn{i}"] = {"word": "fails, new", "value": 999}
    cases.append({"case": "other_cases", "status": "done", "checks": extra_checks})
    return {"cases": cases, "options": {"asked": ["listless_slim_f32"]}}


class TestAnalyse(unittest.TestCase):
    def test_ptxas_gate_pass_and_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "ptxas.txt"
            p.write_text(_make_ptxas_text(spill=0, pair_regs=64))
            ok = analyse.parse_ptxas(p)
            self.assertTrue(ok["passed"])

            p.write_text(_make_ptxas_text(spill=8, pair_regs=64))
            self.assertFalse(analyse.parse_ptxas(p)["passed"])

            p.write_text(_make_ptxas_text(spill=0, pair_regs=65))
            self.assertFalse(analyse.parse_ptxas(p)["passed"])

    def test_full_set_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "result.json").write_text(json.dumps(_make_full_set_json()))
            ok = analyse.evaluate_full_set(d, min_passing_checks=38, require_cures_gates=True)
            self.assertTrue(ok["passed"])
            self.assertEqual(ok["passing_checks"], 39)

            (d / "result.json").write_text(json.dumps(_make_full_set_json(fails_new=1)))
            self.assertFalse(analyse.evaluate_full_set(d, 38, True)["passed"])

            (d / "result.json").write_text(json.dumps(_make_full_set_json(ring_cbt=1)))
            self.assertFalse(analyse.evaluate_full_set(d, 38, True)["passed"])

            (d / "result.json").write_text(json.dumps(_make_full_set_json(tank_fail=True)))
            self.assertFalse(analyse.evaluate_full_set(d, 38, True)["passed"])

            (d / "result.json").write_text(json.dumps(_make_full_set_json(rest_edges_fail=True)))
            self.assertFalse(analyse.evaluate_full_set(d, 38, True)["passed"])

            (d / "result.json").write_text(json.dumps(_make_full_set_json(film_roll_stop=0.20)))
            self.assertFalse(analyse.evaluate_full_set(d, 38, True)["passed"])

    def test_precommitted_verdicts(self) -> None:
        s1_pass = {"passed": True, "non_speedup_passed": True, "checks": {"speedup_ge_105": True}}
        s1_sub105 = {"passed": False, "non_speedup_passed": True, "checks": {"speedup_ge_105": False}}
        s1_fail = {"passed": False, "non_speedup_passed": False, "checks": {"speedup_ge_105": True}}
        s2_pass = {"passed": True}
        s2_fail = {"passed": False}

        self.assertEqual(analyse.compute_verdict(True, s1_pass, s2_pass), "pass_cuda_floor_030")
        self.assertEqual(analyse.compute_verdict(True, s1_sub105, s2_pass), "pass_full_set_sub_105")
        self.assertEqual(analyse.compute_verdict(False, s1_pass, s2_pass), "failed")
        self.assertEqual(analyse.compute_verdict(True, s1_fail, s2_pass), "failed")
        self.assertEqual(analyse.compute_verdict(True, s1_pass, s2_fail), "failed")


if __name__ == "__main__":
    unittest.main()
