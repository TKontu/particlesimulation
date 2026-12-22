#!/usr/bin/env python3
"""Offline unit tests for validation/runs/M1-118/tank_h40_low_mach_gate/analyse.py (R26/A96)."""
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


class TestLowMachGateAnalyse(unittest.TestCase):
    def test_patch_state_header_inserts_low_mach_cut_alphabetically(self) -> None:
        raw = make_fake_psstate()
        patched = analyse.patch_state_header(
            raw,
            {
                "wall_map_corner_convex_only": True,
                "riemann_dissipation_min_beta": 1.0,
                "riemann_dissipation_low_mach_cut": 2e-4,
                "shift_single_precision": True,
                "listless_float4": True,
            },
        )
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        n_old = struct.unpack("<Q", raw[12:20])[0]
        n_new = struct.unpack("<Q", patched[12:20])[0]
        self.assertEqual(patched[20 + n_new : -8], raw[20 + n_old : -8])
        head_bytes = patched[20 : 20 + n_new]
        head = json.loads(head_bytes)
        w = head["case"]["wcsph"]
        self.assertEqual(list(w.keys()), sorted(w.keys()))
        self.assertEqual(w["riemann_dissipation_low_mach_cut"], 0.0002)
        self.assertEqual(w["riemann_dissipation_min_beta"], 1.0)
        self.assertTrue(w["wall_map_corner_convex_only"])
        self.assertTrue(w["listless_float4"])
        at = head_bytes.index(b'"case":') + 7
        _, clen = json.JSONDecoder().raw_decode(head_bytes[at:].decode("utf-8"))
        cbytes = head_bytes[at : at + len(head_bytes[at:].decode("utf-8")[:clen].encode("utf-8"))]
        self.assertEqual(head["case_fnv1a64"], f"{analyse.fnv1a64(cbytes):016x}")

    def test_tank_watch_limits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "history.csv").write_text("t_s,fastest_m_s,rms_m_s\n0.5,0.002,0.0004\n1.5,0.0031,0.0003\n")
            (d / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 0,
                        "code_revision": "abc",
                        "fastest_at_end_m_s": 0.0031,
                        "pressure_samples": [{"depth_fraction": 0.5, "relative_error": -0.014}],
                        "inside_tank": 16000,
                    }
                )
            )
            r = analyse.judge_tank_watch_run(d)
            self.assertTrue(r["passed"])
            self.assertAlmostEqual(r["end_fastest_mm_s"], 3.1, places=3)

            (d / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 0,
                        "fastest_at_end_m_s": 0.0101,
                        "pressure_samples": [{"depth_fraction": 0.5, "relative_error": -0.014}],
                        "inside_tank": 16000,
                    }
                )
            )
            self.assertFalse(analyse.judge_tank_watch_run(d)["passed"])

    def test_format_table_and_determinism(self) -> None:
        fake = {
            "verdict": "passed",
            "winning_candidate": "primary",
            "baseline_mixed_2mm_listless": {
                "status": "done",
                "metrics": {"torque_nm": 0.11936, "particle_steps_per_s": 2500000.0},
            },
            "candidates": {
                "primary": {
                    "candidate": "primary",
                    "label": analyse.CANDIDATES["primary"]["label"],
                    "passed": True,
                    "tank_h40": {
                        "passed_5_of_5": True,
                        "orders": {
                            f"order_{k}": {
                                "status": "done",
                                "passed": True,
                                "order_seed": k,
                                "end_fastest_mm_s": 2.9 + 0.1 * k,
                                "late_mean_fastest_mm_s": 2.8,
                                "late_max_fastest_mm_s": 3.5,
                                "end_rms_mm_s": 0.25,
                                "worst_pressure_error_pct": 1.48,
                                "inside_tank": 16000,
                                "guard_uses": 0,
                            }
                            for k in range(5)
                        },
                    },
                    "rest_edges_4mm": {
                        "status": "done",
                        "passed": True,
                        "metrics": {"sump_scatter_pa": 68.5, "housing_guard_uses": 0, "box_guard_uses": 0},
                    },
                    "dynamic": {
                        "ring_2mm": {
                            "status": "done",
                            "passed": True,
                            "metrics": {
                                "drag_D_14ms": 0.9076,
                                "drag_delta_pct": 0.011,
                                "deepest_oil_in_wall_spacings": -0.3215,
                                "oil_inside_gap": True,
                            },
                        },
                        "splash_4mm": {
                            "status": "done",
                            "passed": True,
                            "metrics": {
                                "torque_nm": 0.1450,
                                "torque_delta_pct": 0.21,
                                "put_back_pct": 0.0840,
                                "put_back_delta_pp": -0.0003,
                                "sump_scatter_pa": 82.1,
                                "runaways": 0,
                            },
                        },
                        "mixed_2mm": {
                            "status": "done",
                            "passed": True,
                            "metrics": {
                                "torque_nm": 0.11937,
                                "torque_delta_pct": 0.008,
                                "runaways": 1,
                                "ledger_closes": True,
                            },
                        },
                        "mixed_2mm_listless": {
                            "status": "done",
                            "passed": True,
                            "metrics": {
                                "torque_nm": 0.11937,
                                "torque_delta_pct": 0.008,
                                "listless_parity_delta_pct": 0.0,
                                "throughput_delta_pct": -0.4,
                                "runaways": 1,
                                "ledger_closes": True,
                            },
                        },
                        "couette_050_morris": {
                            "status": "done",
                            "passed": True,
                            "metrics": {
                                "torque_error_with_sign_pct": -37.707,
                                "profile_error_pct": 0.74,
                                "torque_delta_pp": 0.0005,
                                "oil_inside_gap": True,
                            },
                        },
                        "couette_050_central": {
                            "status": "done",
                            "passed": True,
                            "metrics": {
                                "torque_error_with_sign_pct": -0.907,
                                "profile_error_pct": 1.968,
                                "torque_delta_pp": -0.0002,
                                "oil_inside_gap": True,
                            },
                        },
                    },
                }
            },
        }
        md1 = analyse.format_table(fake)
        md2 = analyse.format_table(fake)
        self.assertEqual(md1, md2)
        self.assertIn("Overall verdict: **passed**", md1)
        self.assertIn("`couette_050` (`monaghan_central`)", md1)


if __name__ == "__main__":
    unittest.main()
