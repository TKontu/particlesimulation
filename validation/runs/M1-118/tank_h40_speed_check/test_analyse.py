#!/usr/bin/env python3
"""Unit tests for M1-118 tank_h40_speed_check/analyse.py (R26/A105)."""
from __future__ import annotations

import copy
import json
import pathlib
import struct
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # noqa: E402


def _make_run(
    psps: float = 15.8e6,
    gpu_h: float = 0.88,
    torque: float = 0.11809,
    runaways: int = 1,
    ledger: bool = True,
    prog_ok: bool = True,
    vram: float = 610.0,
    wall_s: float = 43.5,
    loop_s: float = 42.8,
    gsum_s: float = 41.5,
    fluid_ms: float = 4.82,
) -> dict:
    return {
        "status": "done",
        "steps": 1996,
        "particles": 340000,
        "dt_s": 6.818181818181818e-06,
        "simulated_s": 0.013609091,
        "wall_time_s": wall_s,
        "saving_s": wall_s - loop_s,
        "loop_s": loop_s,
        "gpu_stage_sum_s": gsum_s,
        "uncovered_fraction_of_wall": 0.04,
        "particle_steps_per_s": psps,
        "m_psps": round(psps / 1e6, 4),
        "gross_m_psps": round(psps / 1e6 * 0.98, 4),
        "gpu_h_per_s": gpu_h,
        "gross_gpu_h_per_s": round(gpu_h * 1.015, 5),
        "peak_vram_mib": vram,
        "torque_nm": torque,
        "torque_samples": 10,
        "runaways": runaways,
        "ledger_closes": ledger,
        "program_checks": prog_ok,
        "neighbour_lists": {"layout": "listless_float4", "entries": 0},
        "wall_map_stored_as": "f16",
        "stages": {
            "fluid_rates": {"total_s": fluid_ms * 1.996, "mean_ms_per_step": fluid_ms, "runs": 1996, "timed_runs": 61},
            "io": {"total_s": 1.75, "mean_ms_per_step": 0.87675},
        },
        "telemetry": {
            "before": {"clocks_sm_mhz": 1470.0, "temperature_gpu_c": 62.0, "power_draw_w": 68.0},
            "after": {"clocks_sm_mhz": 1462.0, "temperature_gpu_c": 64.0, "power_draw_w": 69.0},
        },
    }


def _passing_inputs():
    p1 = {
        "A1": _make_run(psps=16.00e6, gpu_h=0.870, fluid_ms=4.80),
        "B1": _make_run(psps=15.72e6, gpu_h=0.885, fluid_ms=5.15),
        "A2": _make_run(psps=15.92e6, gpu_h=0.874, fluid_ms=4.82),
        "B2": _make_run(psps=15.66e6, gpu_h=0.889, fluid_ms=5.18),
    }
    p2 = {
        "A_500": _make_run(psps=10.80e6, gpu_h=1.28, torque=0.11936, vram=1150.0, wall_s=15.8, loop_s=15.5, gsum_s=14.9),
        "B_500": _make_run(psps=10.60e6, gpu_h=1.30, torque=0.11936, vram=1150.0, wall_s=16.1, loop_s=15.8, gsum_s=15.2),
    }
    return p1, p2


class TestTankH40SpeedCheck(unittest.TestCase):
    def test_pass_verdict(self):
        p1, p2 = _passing_inputs()
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "pass_gravity_gate_speed")
        self.assertTrue(res["part1_passed"])
        self.assertTrue(res["part2_passed"])
        self.assertEqual(res["failed_gates"], [])
        self.assertAlmostEqual(res["part1_summary"]["delta_psps_pct"], -1.692, places=2)
        self.assertAlmostEqual(res["part1_stage_comparison"]["fluid_rates"]["ratio_B_over_A"], 5.165 / 4.81, places=3)

    def test_fail_part1_repeat_noise(self):
        p1, p2 = _passing_inputs()
        p1["A2"]["particle_steps_per_s"] = 15.50e6  # > 2% diff vs A1=16.00e6
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "fail_gravity_gate_speed")
        self.assertFalse(res["part1_gates"]["repeat_noise_A_le_2pct"])

    def test_fail_part1_speed_overhead(self):
        p1, p2 = _passing_inputs()
        p1["B1"]["particle_steps_per_s"] = 15.20e6
        p1["B2"]["particle_steps_per_s"] = 15.20e6  # -4.76% < -3.0%
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "fail_gravity_gate_speed")
        self.assertFalse(res["part1_gates"]["speed_ratio_ge_0_97"])

    def test_fail_part1_north_star(self):
        p1, p2 = _passing_inputs()
        p1["B1"]["gpu_h_per_s"] = 1.16
        p1["B2"]["gpu_h_per_s"] = 1.17
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "fail_gravity_gate_speed")
        self.assertFalse(res["part1_gates"]["north_star_gpu_h_le_1_15"])

    def test_fail_part1_health_and_vram(self):
        p1, p2 = _passing_inputs()
        p1["B1"]["peak_vram_mib"] = 1250.0
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "fail_gravity_gate_speed")
        self.assertFalse(res["part1_gates"]["health_and_vram_all_ok"])

        p1, p2 = _passing_inputs()
        p1["B2"]["runaways"] = 2
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "fail_gravity_gate_speed")
        self.assertFalse(res["part1_gates"]["health_and_vram_all_ok"])

    def test_fail_part2_speed_and_torque(self):
        p1, p2 = _passing_inputs()
        p2["B_500"]["particle_steps_per_s"] = 10.30e6  # -4.63% < -3.0%
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "fail_gravity_gate_speed")
        self.assertTrue(res["part1_passed"])
        self.assertFalse(res["part2_passed"])

        p1, p2 = _passing_inputs()
        p2["B_500"]["torque_nm"] = 0.1230  # +3.05% > 2.0%
        res = analyse.evaluate(p1, p2)
        self.assertEqual(res["verdict"], "fail_gravity_gate_speed")
        self.assertFalse(res["part2_gates"]["torque_delta_le_2pct"])

    def test_patch_state_header_roundtrip(self):
        case_obj = {"wcsph": {"alpha": 1, "zeta": True}}
        case_bytes = json.dumps(case_obj, separators=(",", ":")).encode("utf-8")
        case_hash = f"{analyse.fnv1a64(case_bytes):016x}"
        head = (
            b'{"case_fnv1a64":"'
            + case_hash.encode("ascii")
            + b'","case":'
            + case_bytes
            + b"}"
        )
        payload = b"FAKEFLUIDDATA1234"
        body = b"PSSTATE\0" + struct.pack("<IQ", 2, len(head)) + head + payload
        raw = body + struct.pack("<Q", analyse.fnv1a64(body))

        patched = analyse.patch_state_header(
            raw,
            {
                "wall_map_corner_convex_only": True,
                "riemann_dissipation_min_beta": 0.5,
                "riemann_dissipation_gravity_cut": 0.018,
                "riemann_dissipation_froude_scale": 40.0,
                "wall_map_half": True,
                "listless_float4": True,
            },
        )
        # Verify checksum
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        new_hlen = struct.unpack("<Q", patched[12:20])[0]
        new_head = json.loads(patched[20 : 20 + new_hlen])
        self.assertEqual(
            list(new_head["case"]["wcsph"].keys()),
            sorted(new_head["case"]["wcsph"].keys()),
        )
        self.assertEqual(patched[20 + new_hlen : -8], payload)

    def test_format_table_deterministic_no_worktree_paths(self):
        p1, p2 = _passing_inputs()
        res = analyse.evaluate(p1, p2)
        t1 = analyse.format_table(res, p1, p2)
        t2 = analyse.format_table(res, copy.deepcopy(p1), copy.deepcopy(p2))
        self.assertEqual(t1, t2)
        self.assertNotIn("/work/particlesimulation-m1-118", t1)


if __name__ == "__main__":
    unittest.main()
