#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-118/jet_barrier_and_speed/analyse.py (R26/A108)."""
from __future__ import annotations

import json
import pathlib
import struct
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # type: ignore  # noqa: E402


def _make_fake_psstate(wcsph: dict) -> bytes:
    case = {"wcsph": wcsph}
    case_bytes = json.dumps(case, separators=(",", ":"), sort_keys=True).encode("utf-8")
    chash = f"{analyse.fnv1a64(case_bytes):016x}"
    head = (
        f'{{"case_fnv1a64":"{chash}","case":'.encode("utf-8")
        + case_bytes
        + b',"elapsed_s":1.25,"n_fluid":0,"host_arrays":[],"arrays":[]}'
    )
    body = b"PSSTATE\0" + struct.pack("<I", 2) + struct.pack("<Q", len(head)) + head + b"\x00\x01\x02\x03"
    return body + struct.pack("<Q", analyse.fnv1a64(body))


class TestAnalyseA108(unittest.TestCase):
    def test_verdict_matrix(self) -> None:
        self.assertEqual(analyse.compute_verdict(True, True, True, True), "pass_all")
        self.assertEqual(analyse.compute_verdict(False, False, True, True), "pass_speed_only")
        self.assertEqual(analyse.compute_verdict(True, False, True, True), "pass_speed_only")
        self.assertEqual(analyse.compute_verdict(True, True, False, True), "pass_physics_only")
        self.assertEqual(analyse.compute_verdict(False, False, False, True), "failed")
        self.assertEqual(analyse.compute_verdict(True, True, True, False), "failed")

    def test_patch_state_header_omits_defaults_and_preserves_checksum(self) -> None:
        raw = _make_fake_psstate({"exact_wall_map": True, "riemann_dissipation_limiter": True})
        patched = analyse.patch_state_header(
            raw,
            {
                "wall_map_reach_test": True,
                "wall_barrier_spacings": 0.48,
                "wall_barrier_stiffness": 0.02,
                "wall_barrier_exponent": 2,  # default 2 must be omitted!
                "wall_barrier_damping": 0.25,
                "riemann_dissipation_min_beta": 0.50,
            },
        )
        self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
        hlen = struct.unpack("<Q", patched[12:20])[0]
        hdr = json.loads(patched[20 : 20 + hlen])
        w = hdr["case"]["wcsph"]
        self.assertEqual(w["wall_barrier_spacings"], 0.48)
        self.assertEqual(w["wall_barrier_stiffness"], 0.02)
        self.assertEqual(w["wall_barrier_damping"], 0.25)
        self.assertNotIn("wall_barrier_exponent", w)
        self.assertNotIn("wall_map_reach_test", w)

        # Non-default exponent 3 MUST be included
        patched3 = analyse.patch_state_header(raw, {"wall_barrier_spacings": 0.45, "wall_barrier_exponent": 3})
        hlen3 = struct.unpack("<Q", patched3[12:20])[0]
        hdr3 = json.loads(patched3[20 : 20 + hlen3])
        self.assertEqual(hdr3["case"]["wcsph"]["wall_barrier_exponent"], 3)

    def test_torque_series_stats(self) -> None:
        rec = {
            "scene": {
                "body_loads": {
                    "step_averaged": True,
                    "bodies": [
                        {
                            "series": [
                                [0.01, [0, 0, 0], 10.0, [0, 0, 0]],
                                [0.02, [0, 0, 0], 0.14, [0, 0, 0]],
                                [0.03, [0, 0, 0], 0.16, [0, 0, 0]],
                            ]
                        }
                    ],
                }
            }
        }
        st = analyse._torque_series_stats(rec)
        self.assertTrue(st["step_averaged"])
        self.assertEqual(st["n_late_samples"], 2)
        self.assertAlmostEqual(st["late_mean_nm"], 0.15, places=6)
        self.assertAlmostEqual(st["late_std_nm"], 0.01, places=6)

    def test_candidate_configs_match_rules(self) -> None:
        self.assertEqual(analyse.CANDIDATES["b1"]["wcsph"]["wall_barrier_spacings"], 0.48)
        self.assertEqual(analyse.CANDIDATES["b1"]["wcsph"]["wall_barrier_stiffness"], 0.02)
        self.assertEqual(analyse.CANDIDATES["b1"]["wcsph"]["wall_barrier_exponent"], 2)
        self.assertEqual(analyse.CANDIDATES["b1"]["wcsph"]["wall_barrier_damping"], 0.25)
        self.assertEqual(analyse.CANDIDATES["b2"]["wcsph"]["wall_barrier_spacings"], 0.45)
        self.assertEqual(analyse.CANDIDATES["b2"]["wcsph"]["wall_barrier_stiffness"], 0.05)
        self.assertEqual(analyse.CANDIDATES["b2"]["wcsph"]["wall_barrier_exponent"], 3)
        self.assertEqual(analyse.CANDIDATES["b2"]["wcsph"]["wall_barrier_damping"], 0.25)


if __name__ == "__main__":
    unittest.main()
