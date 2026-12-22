#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-118/jet_c2c_tune/analyse.py (R26/A104)."""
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
    def test_candidate_parameters(self):
        t1 = analyse.CANDIDATES["t1"]["wcsph"]
        self.assertEqual(t1["wall_density_prescribed_velocity"], True)
        self.assertEqual(t1["wall_density_ghost_ramp_spacings"], 0.50)
        self.assertEqual(t1["wall_density_ghost_within_spacings"], 0.75)
        self.assertEqual(t1["wall_density_ghost_impact_mach"], 0.0015)
        self.assertEqual(t1["density_reset_two_sided_below_ksum"], 0.90)

        t2 = analyse.CANDIDATES["t2"]["wcsph"]
        self.assertEqual(t2["wall_density_prescribed_velocity"], True)
        self.assertEqual(t2["wall_density_ghost_ramp_spacings"], 0.55)
        self.assertEqual(t2["wall_density_ghost_within_spacings"], 0.0)
        self.assertEqual(t2["wall_density_ghost_impact_mach"], 0.0)
        self.assertEqual(t2["density_reset_two_sided_below_ksum"], 0.90)

    def test_patch_state_header_t1_and_t2(self):
        raw = make_dummy_psstate(
            {
                "density_reset_interval_steps": 100,
                "density_reset_two_sided": True,
                "exact_wall_map": True,
                "wall_density_ghost_within_spacings": 0.0,
                "wall_density_prescribed_velocity": False,
            }
        )
        patched_t1 = analyse.patch_state_header(raw, {**analyse.CANDIDATES["t1"]["wcsph"], **analyse.LISTLESS_OPTS})
        self.assertEqual(struct.unpack("<Q", patched_t1[-8:])[0], analyse.fnv1a64(patched_t1[:-8]))
        head_len = struct.unpack("<Q", patched_t1[12:20])[0]
        w1 = json.loads(patched_t1[20 : 20 + head_len])["case"]["wcsph"]
        self.assertEqual(w1["wall_density_ghost_ramp_spacings"], 0.50)
        self.assertEqual(w1["wall_density_ghost_within_spacings"], 0.75)
        self.assertEqual(w1["wall_density_ghost_impact_mach"], 0.0015)
        self.assertEqual(w1["density_reset_two_sided_below_ksum"], 0.90)
        self.assertEqual(w1["listless_float4"], True)
        self.assertNotIn("wall_map_reach_test", w1)
        self.assertEqual(list(w1.keys()), sorted(w1.keys()))
        self.assertEqual(patched_t1[20 + head_len : -8], b"\x01\x02\x03\x04")

        patched_t2 = analyse.patch_state_header(raw, analyse.CANDIDATES["t2"]["wcsph"])
        self.assertEqual(struct.unpack("<Q", patched_t2[-8:])[0], analyse.fnv1a64(patched_t2[:-8]))
        head_len2 = struct.unpack("<Q", patched_t2[12:20])[0]
        w2 = json.loads(patched_t2[20 : 20 + head_len2])["case"]["wcsph"]
        self.assertEqual(w2["wall_density_ghost_ramp_spacings"], 0.55)
        self.assertEqual(w2["wall_density_ghost_within_spacings"], 0.0)
        self.assertNotIn("wall_density_ghost_impact_mach", w2)
        self.assertEqual(w2["density_reset_two_sided_below_ksum"], 0.90)

    def test_select_stage2_and_verdict(self):
        # T1 preferred if both pass
        self.assertEqual(
            analyse.select_stage2_candidate({"t1": {"stage1_passed": True}, "t2": {"stage1_passed": True}}),
            "t1",
        )
        # T2 selected if only T2 passes
        self.assertEqual(
            analyse.select_stage2_candidate({"t1": {"stage1_passed": False}, "t2": {"stage1_passed": True}}),
            "t2",
        )
        # None if neither passes
        self.assertIsNone(
            analyse.select_stage2_candidate({"t1": {"stage1_passed": False}, "t2": {"stage1_passed": False}}),
        )

        self.assertEqual(analyse.compute_verdict(None, None), "stage1_no_operating_point")
        self.assertEqual(analyse.compute_verdict("t1", {"stage2_passed": True}), "passed_t1")
        self.assertEqual(analyse.compute_verdict("t2", {"stage2_passed": True}), "passed_t2")
        self.assertEqual(analyse.compute_verdict("t1", {"stage2_passed": False}), "stage2_failed_t1")
        self.assertEqual(analyse.compute_verdict("t2", {"stage2_passed": False}), "stage2_failed_t2")

    def test_build_diagnostics(self):
        fake_s1 = {
            "t1": {
                "stage1_passed": False,
                "stage1": {
                    "jet_032": {"std_t_signed": 0.012, "guard_uses": 35_000},
                    "fall_4mm": {"metrics": {"folded_excess_points": 1.25}},
                    "splash_4mm": {"guard_uses": 2_500, "metrics": {"torque_nm": 0.165}, "torque_delta_pct": 14.03},
                },
            },
            "t2": {
                "stage1_passed": False,
                "stage1": {
                    "jet_032": {"std_t_signed": 0.015, "guard_uses": 42_000},
                    "fall_4mm": {"metrics": {"folded_excess_points": 3.40}},
                    "splash_4mm": {"guard_uses": 3_100, "metrics": {"torque_nm": 0.172}, "torque_delta_pct": 18.87},
                },
            },
        }
        d = analyse.build_diagnostics(fake_s1)
        self.assertTrue(d["a_sawtooth_below_ksum_090"]["silenced_t1"])
        self.assertTrue(d["a_sawtooth_below_ksum_090"]["silenced_t2"])
        self.assertTrue(d["b_fall_4mm_and_wall_excluded_reset"]["t1_held_below_3pp"])
        self.assertFalse(d["b_fall_4mm_and_wall_excluded_reset"]["t2_held_below_3pp"])
        self.assertTrue(d["b_fall_4mm_and_wall_excluded_reset"]["needs_a103_stage2_wall_excluded_reset"])
        self.assertTrue(d["c_ramp_guard_torque_and_rank3"]["rank3_decoupling_needed_for_5pct_or_pass"])


if __name__ == "__main__":
    unittest.main()
