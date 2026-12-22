#!/usr/bin/env python3
"""Unit tests for M1-118 R26/A106 listless_thin_suction/analyse.py."""
from __future__ import annotations

import json
import pathlib
import struct
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyse  # noqa: E402


def _make_fake_psstate(wcsph: dict) -> bytes:
    case = {"wcsph": wcsph}
    case_bytes = json.dumps(case, separators=(",", ":"), sort_keys=True).encode("utf-8")
    case_hash = f"{analyse.fnv1a64(case_bytes):016x}"
    hdr = json.dumps(
        {
            "case_fnv1a64": case_hash,
            "case": case,
            "host_arrays": 0,
            "time_s": 3.0,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    body = b"PSSTATE\0" + struct.pack("<IQ", 2, len(hdr)) + hdr + b"\x00" * 16
    return body + struct.pack("<Q", analyse.fnv1a64(body))


def _healthy_small_set(all_pass: bool = True) -> dict:
    return {
        "splash_4mm": {"status": "done", "healthy": True, "passed": all_pass, "m109_checks_passed": 9, "m109_checks_total": 9, "disk_torque_nm": 0.144, "torque_delta_pct": -0.5, "put_back_pct": 0.08, "sump_scatter_pa": 40.0, "runaways": 0},
        "ring_2mm": {"status": "done", "healthy": True, "passed": True, "drag_D_14ms": 0.908, "drag_delta_pct": 0.05, "guard_uses": 0},
        "rest_4mm": {"status": "done", "healthy": True, "passed": True, "sump_scatter_pa": 50.0, "guard_uses": 0},
        "mixed_2mm_std": {"status": "done", "healthy": True, "passed": True, "disk_torque_nm": 0.119, "torque_delta_pct": -0.3, "runaways": 0, "ledger_closes": True},
        "mixed_2mm_listless": {"status": "done", "healthy": True, "passed": True, "disk_torque_nm": 0.119, "torque_delta_pct": -0.3, "listless_parity_pct": 0.01, "runaways": 0, "ledger_closes": True},
    }


def _fzg_fixture(op11_1mm_torque: float = 0.0056, op11_1mm_oil: float = 0.20, healthy: bool = True) -> tuple[dict, dict]:
    ref = {}
    fzg = {}
    for dp in (2.0, 1.0):
        tag = f"{int(dp)}mm"
        for op in ("op11", "op03"):
            ref[f"fzg_width_wheel_{op}_{tag}_locked_baseline"] = {
                "torque_nm": 0.014,
                "power_w": 4.0,
                "oil_carried": 0.24,
                "wall_map_guard_uses": 400000,
            }
            ref[f"fzg_width_wheel_{op}_{tag}_no_wall_suction"] = {
                "torque_nm": 0.0055,
                "power_w": 1.6,
                "oil_carried": 0.20,
                "wall_map_guard_uses": 120000,
            }
            tq = op11_1mm_torque if (op == "op11" and dp == 1.0) else 0.0056
            oil = op11_1mm_oil if (op == "op11" and dp == 1.0) else 0.205
            fzg[analyse.fzg_case_id(op, dp)] = {
                "id": analyse.fzg_case_id(op, dp),
                "healthy": healthy,
                "torque_nm": tq,
                "power_w": tq * 286.3,
                "oil_carried": oil,
                "wall_map_guard_uses": 130000,
                "n_near_gear_start": 20000,
                "n_near_gear_end": 3000,
                "near_gear_drop_pct": -85.0,
            }
    return fzg, ref


class TestAnalyse(unittest.TestCase):
    def test_patch_state_header_replaces_and_inserts_cleanly(self) -> None:
        raw = _make_fake_psstate(
            {
                "exact_wall_map": True,
                "no_suction_below_kernel_sum": 0.0,
                "tensile_pressure_floor_pa": -100000.0,
                "wall_pressure_non_negative": False,
            }
        )
        patched = analyse.patch_state_header(
            raw,
            {
                "listless_float4": True,
                "no_suction_below_kernel_sum": 0.75,
                "shift_single_precision": True,
                "tensile_pressure_floor_pa": None,
                "wall_map_corner_convex_only": True,
                "wall_map_reach_test": True,
            },
        )
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        hl = struct.unpack("<Q", patched[12:20])[0]
        hdr = json.loads(patched[20 : 20 + hl])
        w = hdr["case"]["wcsph"]
        self.assertEqual(w["no_suction_below_kernel_sum"], 0.75)
        self.assertIsNone(w["tensile_pressure_floor_pa"])
        self.assertTrue(w["listless_float4"])
        self.assertTrue(w["wall_map_corner_convex_only"])

    def test_verdict_pass_thin_suction_cured(self) -> None:
        fzg, ref = _fzg_fixture(op11_1mm_torque=0.0056, op11_1mm_oil=0.205, healthy=True)
        j = analyse.compute_verdict(fzg, ref, True, _healthy_small_set(True))
        self.assertEqual(j["verdict"], "pass_thin_suction_cured")
        self.assertTrue(j["op11_1mm_nws_gate_passed"])
        self.assertTrue(j["small_set_all_passed"])

    def test_verdict_partial_or_sensitive(self) -> None:
        # Miss OP-11 1mm torque vs nws gate (> 5%)
        fzg, ref = _fzg_fixture(op11_1mm_torque=0.0070, op11_1mm_oil=0.205, healthy=True)
        j = analyse.compute_verdict(fzg, ref, True, _healthy_small_set(True))
        self.assertEqual(j["verdict"], "partial_or_sensitive")
        self.assertFalse(j["op11_1mm_nws_gate_passed"])

        # Or miss small-set gate
        fzg2, ref2 = _fzg_fixture(op11_1mm_torque=0.0056, op11_1mm_oil=0.205, healthy=True)
        j2 = analyse.compute_verdict(fzg2, ref2, True, _healthy_small_set(False))
        self.assertEqual(j2["verdict"], "partial_or_sensitive")
        self.assertFalse(j2["small_set_all_passed"])

    def test_verdict_unhealthy_or_failed(self) -> None:
        fzg, ref = _fzg_fixture(healthy=False)
        j = analyse.compute_verdict(fzg, ref, True, _healthy_small_set(True))
        self.assertEqual(j["verdict"], "unhealthy_or_failed")

        fzg_ok, ref_ok = _fzg_fixture(healthy=True)
        j_bad_hash = analyse.compute_verdict(fzg_ok, ref_ok, False, _healthy_small_set(True))
        self.assertEqual(j_bad_hash["verdict"], "unhealthy_or_failed")

    def test_deterministic_markdown_formatting_and_no_worktree_paths(self) -> None:
        fzg, ref = _fzg_fixture(healthy=True)
        ss = _healthy_small_set(True)
        j = analyse.compute_verdict(fzg, ref, True, ss)
        res = {"judgment": j, "small_set": ss}
        t1 = analyse.format_table_md(res)
        t2 = analyse.format_table_md(res)
        s1 = analyse.format_summary_md(res)
        s2 = analyse.format_summary_md(res)
        self.assertEqual(t1, t2)
        self.assertEqual(s1, s2)
        self.assertNotIn("listless-thin-suction", t1)
        self.assertNotIn("listless-thin-suction", s1)


if __name__ == "__main__":
    unittest.main()
