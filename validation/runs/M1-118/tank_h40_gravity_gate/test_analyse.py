#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-118/tank_h40_gravity_gate/analyse.py (R26/A102).

LLM-built (R26/A102), not expert-reviewed.
"""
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


def _make_fake_psstate(wcsph: dict) -> bytes:
    case_obj = {"wcsph": dict(sorted(wcsph.items()))}
    case_bytes = json.dumps(case_obj, separators=(",", ":")).encode("utf-8")
    chash = f"{analyse.fnv1a64(case_bytes):016x}"
    header_obj = {"case": case_obj, "case_fnv1a64": chash, "step": 10}
    head = json.dumps(header_obj, separators=(",", ":")).encode("utf-8")
    payload = b"\x11\x22\x33\x44\x55\x66\x77\x88" * 4
    body = b"PSSTATE\0" + struct.pack("<IQ", 2, len(head)) + head + payload
    return body + struct.pack("<Q", analyse.fnv1a64(body))


class TestGravityGateAnalyse(unittest.TestCase):
    def test_patch_state_header_inserts_gravity_gate_keys_alphabetically(self) -> None:
        raw = _make_fake_psstate(
            {
                "exact_wall_map": True,
                "riemann_dissipation_limiter": True,
                "wall_map_corner_exact_normal": True,
            }
        )
        patched = analyse.patch_state_header(
            raw,
            {
                "wall_map_corner_convex_only": True,
                "riemann_dissipation_min_beta": 0.5,
                "riemann_dissipation_gravity_cut": 0.018,
                "riemann_dissipation_froude_scale": 40.0,
            },
        )
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        hlen = struct.unpack("<Q", patched[12:20])[0]
        head = json.loads(patched[20 : 20 + hlen])
        w = head["case"]["wcsph"]
        self.assertEqual(list(w.keys()), sorted(w.keys()))
        self.assertEqual(w["riemann_dissipation_gravity_cut"], 0.018)
        self.assertEqual(w["riemann_dissipation_froude_scale"], 40.0)
        self.assertEqual(w["riemann_dissipation_min_beta"], 0.5)
        self.assertTrue(w["wall_map_corner_convex_only"])
        # Payload bytes unchanged
        old_hlen = struct.unpack("<Q", raw[12:20])[0]
        self.assertEqual(patched[20 + hlen : -8], raw[20 + old_hlen : -8])

    def test_decide_stage1_fallback_branches(self) -> None:
        ok_t = {"passed": True}
        fail_t = {"passed": False}
        ok_re = {"passed": True, "metrics": {"sump_scatter_pa": 60.0}}
        fail_re = {"passed": False, "metrics": {"sump_scatter_pa": 103.5}}
        ok_sp = {"passed": True, "metrics": {"torque_delta_pct": -2.0}}
        fail_sp_low = {"passed": False, "metrics": {"torque_delta_pct": -7.5}}
        fail_sp_high = {"passed": False, "metrics": {"torque_delta_pct": +6.0}}

        self.assertEqual(
            analyse.decide_stage1_fallback_from_eval(
                {"passed": True, "tank_order_0": ok_t, "rest_edges_order_0": ok_re, "splash_4mm": ok_sp}
            ),
            "stage2:primary",
        )
        self.assertEqual(
            analyse.decide_stage1_fallback_from_eval(
                {"passed": False, "tank_order_0": ok_t, "rest_edges_order_0": ok_re, "splash_4mm": fail_sp_low}
            ),
            "fallback:fallback_2a",
        )
        self.assertEqual(
            analyse.decide_stage1_fallback_from_eval(
                {"passed": False, "tank_order_0": ok_t, "rest_edges_order_0": ok_re, "splash_4mm": fail_sp_high}
            ),
            "stop:none",
        )
        self.assertEqual(
            analyse.decide_stage1_fallback_from_eval(
                {"passed": False, "tank_order_0": ok_t, "rest_edges_order_0": fail_re, "splash_4mm": ok_sp}
            ),
            "fallback:fallback_2b",
        )
        self.assertEqual(
            analyse.decide_stage1_fallback_from_eval(
                {"passed": False, "tank_order_0": fail_t, "rest_edges_order_0": ok_re, "splash_4mm": ok_sp}
            ),
            "stop:none",
        )
        self.assertEqual(
            analyse.decide_stage1_fallback_from_eval(
                {"passed": False, "tank_order_0": ok_t, "rest_edges_order_0": fail_re, "splash_4mm": fail_sp_low}
            ),
            "stop:none",
        )

    def test_deterministic_json_and_table_formatting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            pdir = out / "primary/tank_order_0"
            pdir.mkdir(parents=True)
            (pdir / "result.json").write_text(
                json.dumps(
                    {
                        "order_seed": 0,
                        "code_revision": "deadbeef",
                        "fastest_at_end_m_s": 0.0021,
                        "pressure_samples": [{"relative_error": 0.015}],
                        "inside_tank": 16000,
                        "wall_map_guard": {"uses": 0},
                    }
                )
            )
            r1 = analyse.evaluate_all(out)
            r2 = analyse.evaluate_all(out)
            self.assertEqual(json.dumps(r1, indent=2), json.dumps(r2, indent=2))
            self.assertEqual(analyse.format_table(r1), analyse.format_table(r2))
            self.assertEqual(r1["verdict"], "stage1_failed")
            self.assertIn("primary/tank_order_0/result.json", r1["raw_sha256"])


if __name__ == "__main__":
    unittest.main()
