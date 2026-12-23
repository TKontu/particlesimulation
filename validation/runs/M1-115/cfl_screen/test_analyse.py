#!/usr/bin/env python3
"""Unit tests for validation/runs/M1-115/cfl_screen/analyse.py (R26/A109)."""
from __future__ import annotations

import json
import math
import pathlib
import struct
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse  # type: ignore  # noqa: E402


def _make_fake_psstate(wcsph: dict, payload: bytes = b"\x11\x22\x33\x44\x55\x66\x77\x88") -> bytes:
    case = {
        "density_kg_m3": 850.0,
        "sound_speed_m_s": 100.0,
        "spacing_m": 0.002,
        "wcsph": wcsph,
    }
    case_bytes = json.dumps(case, separators=(",", ":"), sort_keys=True).encode("utf-8")
    chash = f"{analyse.fnv1a64(case_bytes):016x}"
    dt0 = 0.25 * (1.5 * 0.002) / (1.1 * 100.0)
    dt0_bits = struct.unpack("<Q", struct.pack("<d", dt0))[0]
    head = (
        f'{{"case":'.encode("utf-8")
        + case_bytes
        + f',"case_fnv1a64":"{chash}","saved_by":{{"code_revision":"abc"}},"step":439999,"time_s":2.9999931818181818,"steps":440000,"end_time_bits":4613937818241073152,"dt_bits":{dt0_bits},"host_arrays":0,"resumes":[{{"step":43999,"time_s":0.2999931818181818}}]}}'.encode(
            "utf-8"
        )
    )
    body = b"PSSTATE\0" + struct.pack("<I", 2) + struct.pack("<Q", len(head)) + head + payload
    return body + struct.pack("<Q", analyse.fnv1a64(body))


class TestAnalyseA109(unittest.TestCase):
    def test_base_2mm_expected_steps_match_spec(self) -> None:
        for cfl, want_steps in [(0.25, 1996), (0.34, 1468), (0.41, 1217), (0.50, 998)]:
            dt_s, start_step, run_steps = analyse.base_2mm_dt_and_step(cfl)
            self.assertEqual(run_steps, want_steps, f"cfl={cfl}")
            self.assertAlmostEqual(run_steps * dt_s, 0.013609, delta=5e-6)
            self.assertGreater(start_step, 200_000)

    def test_jet_cfl_scaling_and_const_reset(self) -> None:
        self.assertAlmostEqual(analyse.jet_cfl_for_target(0.25), 0.2727272727272727, places=12)
        self.assertAlmostEqual(analyse.jet_cfl_for_target(0.34), (1.2 / 1.1) * 0.34, places=12)
        self.assertEqual(analyse.const_ms_reset_interval(0.25), 100)
        self.assertEqual(analyse.const_ms_reset_interval(0.34), 74)
        self.assertEqual(analyse.const_ms_reset_interval(0.41), 61)
        self.assertEqual(analyse.const_ms_reset_interval(0.50), 50)

    def test_patch_state_header_synthetic_preserves_arrays_and_checksum(self) -> None:
        payload = bytes(range(256)) * 4
        raw = _make_fake_psstate({"cfl": 0.25, "exact_wall_map": True, "h_ratio": 1.5}, payload=payload)
        opts = {"wall_map_half": True, "shift_single_precision": True, "listless_float4": True, "wall_map_reach_test": True, "reorder_every": 1000}

        for cfl, want_steps in [(0.25, 1996), (0.34, 1468), (0.41, 1217), (0.50, 998)]:
            patched = analyse.patch_state_header(raw, opts, cfl_target=cfl)
            # Checksum valid
            self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
            hlen = struct.unpack("<Q", patched[12:20])[0]
            # Payload byte-for-byte identical
            self.assertEqual(patched[20 + hlen : -8], payload)
            head = patched[20 : 20 + hlen]
            hdr = json.loads(head)
            # case_fnv1a64 matches exact case slice
            at = head.index(b'"case":') + 7
            _, clen = json.JSONDecoder().raw_decode(head[at:].decode("utf-8"))
            cbytes = head[at : at + len(head[at:].decode("utf-8")[:clen].encode("utf-8"))]
            self.assertEqual(hdr["case_fnv1a64"], f"{analyse.fnv1a64(cbytes):016x}")
            # wcsph fields right
            w = hdr["case"]["wcsph"]
            self.assertAlmostEqual(w["cfl"], cfl, places=12)
            self.assertTrue(w["listless_float4"])
            self.assertTrue(w["wall_map_half"])
            self.assertTrue(w["shift_single_precision"])
            self.assertNotIn("wall_map_reach_test", w)
            self.assertNotIn("reorder_every", w)
            # resumes entry untouched
            self.assertEqual(hdr["resumes"][0]["step"], 43999)
            # steps_to(3.0136) - step matches expected
            dt_new = struct.unpack("<d", struct.pack("<Q", hdr["dt_bits"]))[0]
            steps_to = int(math.ceil(3.0136 / dt_new - 1e-6))
            self.assertEqual(steps_to - hdr["step"], want_steps)

    def test_patch_real_base_2mm_state_if_present(self) -> None:
        if not analyse.BASE_2MM_STATE.is_file():
            self.skipTest("base_2mm_3s.bin not present")
        sha_before = analyse.sha256_file(analyse.BASE_2MM_STATE)
        self.assertEqual(sha_before, analyse.BASE_2MM_STATE_SHA256)
        raw = analyse.BASE_2MM_STATE.read_bytes()
        orig_hlen = struct.unpack("<Q", raw[12:20])[0]
        orig_arrays = raw[20 + orig_hlen : -8]

        for cfl, want_steps in [(0.41, 1217)]:
            patched = analyse.patch_state_header(
                raw,
                {"wall_map_half": True, "shift_single_precision": True, "listless_float4": True, **analyse.GRAVITY_GATE_OPTS},
                cfl_target=cfl,
            )
            self.assertEqual(struct.unpack("<Q", patched[-8:])[0], analyse.fnv1a64(patched[:-8]))
            hlen = struct.unpack("<Q", patched[12:20])[0]
            self.assertEqual(patched[20 + hlen : -8], orig_arrays)
            hdr = json.loads(patched[20 : 20 + hlen])
            dt_new = struct.unpack("<d", struct.pack("<Q", hdr["dt_bits"]))[0]
            steps_to = int(math.ceil(3.0136 / dt_new - 1e-6))
            self.assertEqual(steps_to - hdr["step"], want_steps)

        # Ensure base_2mm_3s.bin is completely untouched
        self.assertEqual(analyse.sha256_file(analyse.BASE_2MM_STATE), sha_before)

    def test_verdict_matrix(self) -> None:
        def mk_s1(pass_map: dict[str, bool]) -> dict:
            return {tag: {"passed": pass_map.get(tag, False)} for tag in analyse.TAG_TO_CFL}

        def mk_s2(entries: dict[str, tuple[bool, float, float]]) -> dict:
            out = {"by_cfl": {}}
            for tag, (ok, ghs, sp) in entries.items():
                out["by_cfl"][tag] = {"status": "done", "passed": ok, "mean_gpu_h_per_s": ghs, "speedup_vs_025": sp}
            return out

        # 0.41 hits <= 0.550
        v, w = analyse.compute_verdict(
            mk_s1({"cfl_025": True, "cfl_034": True, "cfl_041": True}),
            mk_s2({"cfl_025": (True, 0.87, 1.0), "cfl_034": (True, 0.64, 1.36), "cfl_041": (True, 0.54, 1.61)}),
        )
        self.assertEqual((v, w), ("pass_cfl_target_055", 0.41))

        # Only 0.34 passes, > 0.550 but >= 1.25x -> pass_cfl_needs_lever2
        v, w = analyse.compute_verdict(
            mk_s1({"cfl_025": True, "cfl_034": True, "cfl_041": False}),
            mk_s2({"cfl_025": (True, 0.87, 1.0), "cfl_034": (True, 0.64, 1.36), "cfl_041": (True, 0.54, 1.61)}),
        )
        self.assertEqual((v, w), ("pass_cfl_needs_lever2", 0.34))

        # None pass -> failed
        v, w = analyse.compute_verdict(
            mk_s1({"cfl_025": True}),
            mk_s2({"cfl_025": (True, 0.87, 1.0), "cfl_034": (False, 0.64, 1.36)}),
        )
        self.assertEqual((v, w), ("failed", None))


if __name__ == "__main__":
    unittest.main()
