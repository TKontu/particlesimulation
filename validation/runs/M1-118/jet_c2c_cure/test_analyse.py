#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-118/jet_c2c_cure/analyse.py (R26/A99)."""
import json
import pathlib
import struct
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # noqa: E402


def make_dummy_psstate(wcsph: dict) -> bytes:
    case = {"name": "dummy", "wcsph": wcsph}
    case_bytes = json.dumps(case, separators=(",", ":"), sort_keys=True).encode("utf-8")
    case_hash = f"{analyse.fnv1a64(case_bytes):016x}"
    head = (
        b'{"case":'
        + case_bytes
        + b',"case_fnv1a64":"'
        + case_hash.encode("ascii")
        + b'","revision":"test"}'
    )
    payload = b"\x01\x02\x03\x04"
    body = b"PSSTATE\0" + struct.pack("<I", 2) + struct.pack("<Q", len(head)) + head + payload
    return body + struct.pack("<Q", analyse.fnv1a64(body))


class TestAnalyse(unittest.TestCase):
    def test_patch_state_header_inserts_c2c_fields_sorted(self):
        raw = make_dummy_psstate(
            {
                "density_reset_interval_steps": 100,
                "density_reset_two_sided": True,
                "exact_wall_map": True,
                "wall_density_ghost_within_spacings": 0.0,
                "wall_density_prescribed_velocity": False,
            }
        )
        patched = analyse.patch_state_header(
            raw,
            {
                "wall_density_prescribed_velocity": True,
                "wall_density_ghost_ramp_spacings": 0.30,
                "wall_density_ghost_within_spacings": 0.75,
                "wall_density_ghost_impact_mach": 0.0025,
                "density_reset_two_sided_below_ksum": 0.95,
                "listless_float4": True,
                "wall_map_reach_test": True,
            },
        )
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        head_len = struct.unpack("<Q", patched[12:20])[0]
        head = json.loads(patched[20 : 20 + head_len])
        w = head["case"]["wcsph"]
        self.assertEqual(w["wall_density_prescribed_velocity"], True)
        self.assertEqual(w["wall_density_ghost_ramp_spacings"], 0.30)
        self.assertEqual(w["wall_density_ghost_within_spacings"], 0.75)
        self.assertEqual(w["wall_density_ghost_impact_mach"], 0.0025)
        self.assertEqual(w["density_reset_two_sided_below_ksum"], 0.95)
        self.assertEqual(w["listless_float4"], True)
        self.assertNotIn("wall_map_reach_test", w)
        keys = list(w.keys())
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(patched[20 + head_len : -8], b"\x01\x02\x03\x04")

    def test_select_fallback_rules(self):
        ok = {"passed": True}
        bad = {"passed": False}
        all_ok = {k: ok for k in analyse.REQUIRED_SUITE_KEYS}

        # All pass -> no fallback
        self.assertIsNone(analyse.select_fallback({"passed": True, "results": all_ok}))

        # Only fall_4mm fails -> fallback f2a
        only_fall = {**all_ok, "fall_4mm": bad}
        self.assertEqual(analyse.select_fallback({"passed": False, "results": only_fall}), "f2a")

        # Only jet_032 fails (fall/splash/ring/rest pass) -> fallback f2b
        only_jet = {**all_ok, "jet_032": bad}
        self.assertEqual(analyse.select_fallback({"passed": False, "results": only_jet}), "f2b")

        # Both ring_2mm and jet_032 fail -> no fallback
        multi_fail = {**all_ok, "jet_032": bad, "ring_2mm": bad}
        self.assertIsNone(analyse.select_fallback({"passed": False, "results": multi_fail}))

    def test_compute_verdict(self):
        self.assertEqual(analyse.compute_verdict({"id": "c1", "passed": True}, None), "passed_primary")
        self.assertEqual(
            analyse.compute_verdict({"id": "c1", "passed": False}, {"id": "f2a", "passed": True}),
            "passed_fallback_2a",
        )
        self.assertEqual(
            analyse.compute_verdict({"id": "c1", "passed": False}, {"id": "f2b", "passed": True}),
            "passed_fallback_2b",
        )
        self.assertEqual(
            analyse.compute_verdict({"id": "c1", "passed": False}, {"id": "f2a", "passed": False}),
            "failed",
        )
        self.assertEqual(analyse.compute_verdict({"id": "c1", "passed": False}, None), "failed")


if __name__ == "__main__":
    unittest.main()
