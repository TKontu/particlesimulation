#!/usr/bin/env python3
"""Offline unit tests for validation/runs/M1-118/tank_h40_low_mach_tune/analyse.py (R26/A100)."""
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


class TestLowMachTuneAnalyse(unittest.TestCase):
    def test_patch_state_header_inserts_p2_alphabetically(self) -> None:
        raw = make_fake_psstate()
        patched = analyse.patch_state_header(
            raw,
            {
                "wall_map_corner_convex_only": True,
                "riemann_dissipation_min_beta": 0.15,
                "riemann_dissipation_low_mach_cut": 7.5e-5,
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
        self.assertEqual(w["riemann_dissipation_low_mach_cut"], 7.5e-5)
        self.assertEqual(w["riemann_dissipation_min_beta"], 0.15)
        self.assertTrue(w["wall_map_corner_convex_only"])

    def test_select_stage2_picks_largest_tank_speed_margin(self) -> None:
        s1_none = {
            "P1": {"stage1_passed": False, "tank_h40_order_0": {"end_fastest_mm_s": 3.0}},
            "P2": {"stage1_passed": False, "tank_h40_order_0": {"end_fastest_mm_s": 4.0}},
            "P3": {"stage1_passed": False, "tank_h40_order_0": {"end_fastest_mm_s": 5.0}},
        }
        self.assertIsNone(analyse.select_stage2_point(s1_none))

        s1_two = {
            "P1": {"stage1_passed": False, "tank_h40_order_0": {"end_fastest_mm_s": 2.5}},
            "P2": {"stage1_passed": True, "tank_h40_order_0": {"end_fastest_mm_s": 4.2}},
            "P3": {"stage1_passed": True, "tank_h40_order_0": {"end_fastest_mm_s": 6.8}},
        }
        self.assertEqual(analyse.select_stage2_point(s1_two), "P2")

    def test_tank_watch_guard_and_speed_limits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "history.csv").write_text("t_s,fastest_m_s,rms_m_s\n0.5,0.002,0.0004\n1.5,0.0041,0.0003\n")
            (d / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 0,
                        "code_revision": "abc",
                        "fastest_at_end_m_s": 0.0041,
                        "pressure_samples": [{"depth_fraction": 0.5, "relative_error": -0.015}],
                        "inside_tank": 16000,
                        "wall_map_guard": {"uses": 0},
                    }
                )
            )
            r = analyse.judge_tank_watch_run(d)
            self.assertTrue(r["passed"])
            self.assertAlmostEqual(r["end_fastest_mm_s"], 4.1, places=3)

            (d / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 0,
                        "fastest_at_end_m_s": 0.0041,
                        "pressure_samples": [{"depth_fraction": 0.5, "relative_error": -0.015}],
                        "inside_tank": 16000,
                        "wall_map_guard": {"uses": 1},
                    }
                )
            )
            self.assertFalse(analyse.judge_tank_watch_run(d)["passed"])

    def test_response_surface_and_table_determinism(self) -> None:
        fake_s1 = {
            pt: {
                "params": {
                    "riemann_dissipation_min_beta": analyse.POINTS[pt]["riemann_dissipation_min_beta"],
                    "riemann_dissipation_low_mach_cut": analyse.POINTS[pt]["riemann_dissipation_low_mach_cut"],
                    "v_cut_splash_mm_s": 8.0,
                    "v_cut_tank_mm_s": 1.4,
                    "quiescent_nu_art_over_nu_oil": 100.0,
                    "quiescent_nu_art_over_nu_water": 1000.0,
                },
                "tank_h40_order_0": {"end_fastest_mm_s": 5.0, "worst_pressure_error_pct": 1.5, "passed": True},
                "rest_edges_4mm": {"metrics": {"sump_scatter_pa": 40.0}, "passed": True},
                "splash_4mm": {
                    "metrics": {
                        "torque_nm": 0.1300,
                        "torque_delta_pct": -10.16,
                        "put_back_pct": 0.095,
                        "sump_scatter_pa": 55.0,
                    },
                    "passed": False,
                },
            }
            for pt in analyse.STAGE1_ORDER
        }
        surf = analyse.build_response_surface(fake_s1)
        self.assertEqual(len(surf), 5)
        self.assertEqual([r["id"] for r in surf], ["PR350_#1", "PR350_#2", "P1", "P2", "P3"])
        fake_res = {
            "verdict": "stage1_no_operating_point",
            "selected_stage2_point": None,
            "winning_point": None,
            "response_surface_5pt": surf,
            "stage2": None,
        }
        t1 = analyse.format_table(fake_res)
        t2 = analyse.format_table(fake_res)
        self.assertEqual(t1, t2)
        self.assertIn("stage1_no_operating_point", t1)


if __name__ == "__main__":
    unittest.main()
