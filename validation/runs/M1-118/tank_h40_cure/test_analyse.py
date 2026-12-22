#!/usr/bin/env python3
"""Offline unit tests for validation/runs/M1-118/tank_h40_cure/analyse.py (R26/A89)."""
from __future__ import annotations

import json
import pathlib
import struct
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # noqa: E402


def make_fake_psstate() -> bytes:
    case = {
        "name": "base_2mm",
        "wcsph": {
            "exact_wall_map": True,
            "max_neighbours": 192,
            "precision": "f32",
            "riemann_dissipation_limiter": True,
            "sample_depth_fractions": [0.25, 0.5, 0.75],
            "shift_wall_tangent_exact_normal": True,
            "wall_map_corner_exact_normal": True,
        },
    }
    case_bytes = json.dumps(case, separators=(",", ":")).encode("utf-8")
    head_obj = {
        "case": case,
        "case_fnv1a64": f"{analyse.fnv1a64(case_bytes):016x}",
        "step": 439999,
        "time_s": 3.0,
        "host_arrays": 0,
    }
    head = json.dumps(head_obj, separators=(",", ":")).encode("utf-8")
    body = b"\x01\x02\x03\x04" * 16
    raw = b"PSSTATE\0" + struct.pack("<I", 2) + struct.pack("<Q", len(head)) + head + body
    return raw + struct.pack("<Q", analyse.fnv1a64(raw))


class TestTankH40CureAnalyse(unittest.TestCase):
    def test_patch_state_header_preserves_body_and_alphabetical_keys(self) -> None:
        raw = make_fake_psstate()
        patched = analyse.patch_state_header(
            raw,
            {
                "wall_map_corner_convex_only": True,
                "riemann_dissipation_min_beta": 0.05,
                "shift_single_precision": True,
                "listless_float4": True,
            },
        )
        # File checksum valid
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        # Liquid body bytes unchanged
        n_old = struct.unpack("<Q", raw[12:20])[0]
        n_new = struct.unpack("<Q", patched[12:20])[0]
        self.assertEqual(patched[20 + n_new : -8], raw[20 + n_old : -8])
        # Header JSON valid and keys in exact alphabetical order
        head = json.loads(patched[20 : 20 + n_new])
        w = head["case"]["wcsph"]
        self.assertEqual(list(w.keys()), sorted(w.keys()))
        self.assertTrue(w["wall_map_corner_convex_only"])
        self.assertEqual(w["riemann_dissipation_min_beta"], 0.05)
        self.assertTrue(w["shift_single_precision"])
        self.assertTrue(w["listless_float4"])
        # Re-check case_fnv1a64
        head_bytes = patched[20 : 20 + n_new]
        at = head_bytes.index(b'"case":') + 7
        _, clen = json.JSONDecoder().raw_decode(head_bytes[at:].decode("utf-8"))
        cbytes = head_bytes[at : at + len(head_bytes[at:].decode("utf-8")[:clen].encode("utf-8"))]
        self.assertEqual(head["case_fnv1a64"], f"{analyse.fnv1a64(cbytes):016x}")

    def test_evaluate_tank_watch_limits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "history.csv").write_text(
                "t_s,fastest_m_s,rms_m_s\n0.5,0.002,0.0005\n1.25,0.0038,0.0006\n1.5,0.0042,0.00065\n"
            )
            (d / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 2,
                        "code_revision": "abc1234",
                        "fastest_at_end_m_s": 0.0042,
                        "pressure_samples": [
                            {"depth_fraction": 0.25, "relative_error": 0.004},
                            {"depth_fraction": 0.50, "relative_error": -0.0112},
                            {"depth_fraction": 0.75, "relative_error": -0.006},
                        ],
                        "inside_tank": 16000,
                    }
                )
            )
            r = analyse.judge_tank_watch_run(d)
            self.assertTrue(r["passed"])
            self.assertAlmostEqual(r["end_fastest_mm_s"], 4.2, places=3)
            self.assertAlmostEqual(r["worst_pressure_error_pct"], 1.12, places=3)
            # Exceeding 9.9 mm/s fails
            (d / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 2,
                        "fastest_at_end_m_s": 0.00995,
                        "pressure_samples": [{"depth_fraction": 0.5, "relative_error": -0.0112}],
                        "inside_tank": 16000,
                    }
                )
            )
            self.assertFalse(analyse.judge_tank_watch_run(d)["passed"])
            # Missing particle fails
            (d / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 2,
                        "fastest_at_end_m_s": 0.002,
                        "pressure_samples": [{"depth_fraction": 0.5, "relative_error": -0.0112}],
                        "inside_tank": 15999,
                    }
                )
            )
            self.assertFalse(analyse.judge_tank_watch_run(d)["passed"])

    def test_format_table_handles_complete_structure(self) -> None:
        fake = {
            "chosen_beta_min": 0.05,
            "verdict": "passed",
            "stage1_confirm": {
                "status": "done",
                "passed": True,
                "order_seed": 0,
                "end_fastest_mm_s": 1.5,
                "late_mean_fastest_mm_s": 1.2,
                "late_max_fastest_mm_s": 2.0,
                "worst_pressure_error_pct": 1.0,
                "inside_tank": 16000,
            },
            "stage2_sweep": {},
            "stage3_tank_orders": {
                "passed_5_of_5": True,
                "orders": {
                    f"order_{k}": {
                        "status": "done",
                        "passed": True,
                        "order_seed": k,
                        "end_fastest_mm_s": 3.0 + 0.1 * k,
                        "late_mean_fastest_mm_s": 2.8,
                        "late_max_fastest_mm_s": 4.0,
                        "worst_pressure_error_pct": 1.2,
                        "inside_tank": 16000,
                    }
                    for k in range(5)
                },
            },
            "stage4_regressions": {
                "all_passed": True,
                "cases": {
                    "rest_edges_4mm": {
                        "status": "done",
                        "passed": True,
                        "metrics": {"sump_scatter_pa": 88.5, "housing_guard_uses": 0, "box_guard_uses": 0},
                    },
                    "ring_2mm": {
                        "status": "done",
                        "passed": True,
                        "metrics": {"drag_D_14ms": 0.908, "drag_delta_pct": 0.05, "deepest_oil_in_wall_spacings": -0.32, "oil_inside_gap": True},
                    },
                    "splash_4mm": {
                        "status": "done",
                        "passed": True,
                        "metrics": {
                            "torque_nm": 0.145,
                            "torque_delta_pct": 0.2,
                            "put_back_pct": 0.085,
                            "put_back_delta_pp": 0.0007,
                            "sump_scatter_pa": 92.0,
                            "runaways": 0,
                        },
                    },
                    "mixed_2mm": {
                        "status": "done",
                        "passed": True,
                        "metrics": {"torque_nm": 0.1194, "torque_delta_pct": 0.03, "runaways": 1, "ledger_closes": True},
                    },
                    "mixed_2mm_listless": {
                        "status": "done",
                        "passed": True,
                        "metrics": {
                            "torque_nm": 0.1194,
                            "torque_delta_pct": 0.03,
                            "listless_parity_delta_pct": 0.001,
                            "runaways": 1,
                            "ledger_closes": True,
                        },
                    },
                },
            },
        }
        md = analyse.format_table(fake)
        self.assertIn("Overall verdict: **passed**", md)
        self.assertIn("`tank_order_4`", md)
        self.assertIn("`mixed_2mm` (`listless_float4=true`)", md)


if __name__ == "__main__":
    unittest.main()
