#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-118/jet_and_convex_cure/analyse.py (R26/A92)."""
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
    def test_patch_state_header_updates_existing_and_inserts_new_sorted(self):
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
                "wall_density_ghost_within_spacings": 0.5,
                "density_reset_two_sided_below_ksum": 0.97,
                "listless_float4": True,
            },
        )
        # Trailing checksum valid
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        head_len = struct.unpack("<Q", patched[12:20])[0]
        head = json.loads(patched[20 : 20 + head_len])
        w = head["case"]["wcsph"]
        self.assertEqual(w["wall_density_prescribed_velocity"], True)
        self.assertEqual(w["wall_density_ghost_within_spacings"], 0.5)
        self.assertEqual(w["density_reset_two_sided_below_ksum"], 0.97)
        self.assertEqual(w["listless_float4"], True)
        # Keys remain in strict alphabetical order
        keys = list(w.keys())
        self.assertEqual(keys, sorted(keys))
        # Liquid payload bytes unchanged
        self.assertEqual(patched[20 + head_len : -8], b"\x01\x02\x03\x04")

    def test_select_b1_vnear_prefers_smallest_passing_both(self):
        b1 = {
            0.5: {"jet": {"passed": True}, "splash": {"passed": True, "status": "done", "checks": {"a": True}}},
            0.75: {"jet": {"passed": True}, "splash": {"passed": True, "status": "done", "checks": {"a": True}}},
        }
        self.assertEqual(analyse.select_b1_vnear(b1), 0.5)

        b2 = {
            0.5: {"jet": {"passed": True}, "splash": {"passed": False, "status": "done", "checks": {"a": False, "b": True}}},
            0.75: {"jet": {"passed": True}, "splash": {"passed": True, "status": "done", "checks": {"a": True, "b": True}}},
        }
        self.assertEqual(analyse.select_b1_vnear(b2), 0.75)

        b3 = {
            0.5: {"jet": {"passed": False}, "splash": {"passed": False, "status": "done", "checks": {"a": False, "b": False}}},
            0.75: {"jet": {"passed": True}, "splash": {"passed": False, "status": "done", "checks": {"a": False, "b": True}}},
        }
        self.assertEqual(analyse.select_b1_vnear(b3), 0.75)

    def test_compute_verdicts(self):
        ok = {"passed": True}
        bad = {"passed": False}
        sa_ok = {k: ok for k in ["rest_edges_4mm", "ring_2mm", "splash_4mm", "mixed_2mm", "mixed_2mm_listless"]}
        sb_ok = {"selected_results": {k: ok for k in ["jet", "splash", "jet_listless", "rest_4mm", "ring_2mm", "fall_4mm", "mixed_2mm", "mixed_2mm_listless"]}}
        self.assertEqual(analyse.compute_verdicts(sa_ok, sb_ok), ("passed", "passed", "passed"))

        sb_bad = {"selected_results": {**sb_ok["selected_results"], "fall_4mm": bad}}
        self.assertEqual(analyse.compute_verdicts(sa_ok, sb_bad), ("passed", "failed", "stage_a_passed_stage_b_failed"))

        sa_bad = {**sa_ok, "ring_2mm": bad}
        self.assertEqual(analyse.compute_verdicts(sa_bad, sb_ok), ("failed", "passed", "stage_a_failed_stage_b_passed"))
        self.assertEqual(analyse.compute_verdicts(sa_bad, sb_bad), ("failed", "failed", "failed"))


if __name__ == "__main__":
    unittest.main()
