#!/usr/bin/env python3
"""Unit tests for M1-115 R26/A110 shift_cadence_and_fast_reach/analyse.py."""
from __future__ import annotations

import json
import pathlib
import struct
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import analyse  # type: ignore  # noqa: E402


def _make_fake_psstate(wcsph: dict) -> bytes:
    case = {"wcsph": wcsph}
    case_bytes = json.dumps(case, separators=(",", ":"), sort_keys=True).encode("utf-8")
    chash = f"{analyse.fnv1a64(case_bytes):016x}"
    header = json.dumps({"case": case, "case_fnv1a64": chash, "step": 100}, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = b"PSSTATE\0" + struct.pack("<IQ", 2, len(header)) + header + b"\x00\x00\x00\x00"
    return body + struct.pack("<Q", analyse.fnv1a64(body))


class TestAnalyse(unittest.TestCase):
    def test_verdict_table(self) -> None:
        s1b_pass = {"C_034_M3": {"passed": True}, "C_025_M3": {"passed": False}}
        s2_pass = {"C_034_M3": {"passed": True}}
        s2_fail = {"C_034_M3": {"passed": False}}

        v, w = analyse.compute_verdict(True, s1b_pass, s2_pass, True)
        self.assertEqual(v, "pass_target_055")
        self.assertEqual(w, ["C_034_M3"])

        v, w = analyse.compute_verdict(True, s1b_pass, s2_fail, True)
        self.assertEqual(v, "pass_2c_only")
        self.assertEqual(w, [])

        v, w = analyse.compute_verdict(False, s1b_pass, s2_pass, True)
        self.assertEqual(v, "failed")
        self.assertEqual(w, [])

        v, w = analyse.compute_verdict(True, s1b_pass, s2_pass, False)
        self.assertEqual(v, "failed")
        self.assertEqual(w, [])

    def test_patch_state_header_shift_interval(self) -> None:
        raw = _make_fake_psstate({"cfl": 0.25, "particle_shifting": 2.0, "precision": "f32"})
        patched_m1 = analyse.patch_state_header(raw, {"shift_interval_steps": 1, "listless_float4": True})
        hlen = struct.unpack("<Q", patched_m1[12:20])[0]
        hdr1 = json.loads(patched_m1[20 : 20 + hlen])
        self.assertNotIn("shift_interval_steps", hdr1["case"]["wcsph"])
        self.assertTrue(hdr1["case"]["wcsph"]["listless_float4"])
        self.assertEqual(struct.unpack("<Q", patched_m1[-8:])[0], analyse.fnv1a64(patched_m1[:-8]))

        patched_m3 = analyse.patch_state_header(raw, {"shift_interval_steps": 3, "listless_float4": True})
        hlen3 = struct.unpack("<Q", patched_m3[12:20])[0]
        hdr3 = json.loads(patched_m3[20 : 20 + hlen3])
        self.assertEqual(hdr3["case"]["wcsph"]["shift_interval_steps"], 3)
        self.assertEqual(struct.unpack("<Q", patched_m3[-8:])[0], analyse.fnv1a64(patched_m3[:-8]))

    def test_collect_raw_manifest_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "b.json").write_text("{}\n")
            (p / "a.csv").write_text("x,y\n1,2\n")
            m1 = analyse.collect_raw_manifest(p)
            m2 = analyse.collect_raw_manifest(p)
            self.assertEqual(list(m1.keys()), ["a.csv", "b.json"])
            self.assertEqual(m1, m2)


if __name__ == "__main__":
    unittest.main()
