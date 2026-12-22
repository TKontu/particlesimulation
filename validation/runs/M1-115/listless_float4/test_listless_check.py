#!/usr/bin/env python3
"""Unit tests for check_listless.py and run_listless_check.sh (M1-115 Tier-1 Step 2, LLM-built)."""
import json
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
import check_listless as cl  # noqa: E402
from reorder_state import checksum  # noqa: E402


def make_fake_state():
    case_obj = {
        "density_kg_m3": 885.0,
        "wcsph": {
            "exact_wall_map": True,
            "hydrostatic_init": True,
            "max_neighbours": 256,
            "precision": "f32",
            "shift_wall_tangent_exact_normal": True,
            "speed_guard_fraction": 0.1,
        },
    }
    case_bytes = json.dumps(case_obj, separators=(",", ":"), sort_keys=True).encode()
    h = f"{checksum(case_bytes):016x}"
    head = (b'{"case":' + case_bytes + b',"case_fnv1a64":"' + h.encode() + b'","step":439999}')
    body = b"\x01\x02\x03\x04" * 16
    raw = b"PSSTATE\0" + struct.pack("<I", 2) + struct.pack("<Q", len(head)) + head + body
    return raw + struct.pack("<Q", checksum(raw))


class TestListlessCheck(unittest.TestCase):
    def test_state_with_options_A_and_B(self):
        raw = make_fake_state()
        for inc_ll in (False, True):
            out = cl.state_with_options(raw, include_listless=inc_ll)
            self.assertEqual(struct.unpack("<Q", out[-8:])[0], checksum(out[:-8]))
            n = struct.unpack("<Q", out[12:20])[0]
            head = json.loads(out[20:20 + n])
            w = head["case"]["wcsph"]
            self.assertTrue(w.get("shift_single_precision"))
            self.assertEqual(w.get("listless_float4", False), inc_ll)
            # Liquid bits unchanged
            n_old = struct.unpack("<Q", raw[12:20])[0]
            self.assertEqual(out[20 + n:-8], raw[20 + n_old:-8])

    def test_for_side_adds_expected_flags(self):
        s = cl.load_set()
        base = json.dumps({"scene": {"wcsph": {"exact_wall_map": True}}})
        a = json.loads(cl.for_side(s, "mixed_2mm", base, "A"))["scene"]["wcsph"]
        b = json.loads(cl.for_side(s, "mixed_2mm", base, "B"))["scene"]["wcsph"]
        self.assertTrue(a["wall_map_reach_test"] and a["shift_single_precision"])
        self.assertNotIn("listless_float4", a)
        self.assertTrue(b["wall_map_reach_test"] and b["shift_single_precision"] and b["listless_float4"])
        with self.assertRaises(cl.run.Refused):
            cl.for_side(s, "mixed_2mm", json.dumps({"scene": {"wcsph": {"listless_float4": True}}}), "B")

    def test_gain_thresholds(self):
        self.assertIs(cl.gain([1.50, 1.55]), True)
        self.assertIs(cl.gain([1.49, 1.48]), False)
        self.assertIs(cl.gain([1.49, 1.51]), None)
        self.assertIs(cl.gain([1.60]), None)

    def test_orders_has_five_orders(self):
        self.assertEqual(cl.ORDERS, (0, 1, 2, 3, 4))
        self.assertEqual(len(cl.tank_runs()), 10)

    def test_gate_verdicts(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            self.assertEqual(cl.tests(out)[0], cl.OPEN)

            ok_lines = "\n".join(f"test gpu::{t} ... ok" for t in cl.OWN_TESTS)
            summary = "test result: ok. 10 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.00s\n"
            (out / "gpu_tests.log").write_text(ok_lines + "\n" + summary)
            (out / "gpu_tests.exit").write_text("0\n")
            self.assertEqual(cl.tests(out)[0], cl.KEPT)

            # Missing one own test -> OPEN
            (out / "gpu_tests.log").write_text(f"test gpu::{cl.OWN_TESTS[0]} ... ok\n" + summary)
            self.assertEqual(cl.tests(out)[0], cl.OPEN)

            # Own test failed -> REJECTED
            fail_summary = "test result: FAILED. 9 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.00s\n"
            (out / "gpu_tests.log").write_text(
                f"test gpu::{cl.OWN_TESTS[0]} ... FAILED\n"
                + "\n".join(f"test gpu::{t} ... ok" for t in cl.OWN_TESTS[1:])
                + "\n" + fail_summary
            )
            (out / "gpu_tests.exit").write_text("101\n")
            self.assertEqual(cl.tests(out)[0], cl.REJECTED)

            # Unrelated test failed -> OPEN
            (out / "gpu_tests.log").write_text("test other_test ... FAILED\n" + ok_lines + "\n" + fail_summary)
            self.assertEqual(cl.tests(out)[0], cl.OPEN)

            # CUDA driver error -> FAULT
            (out / "gpu_tests.log").write_text(
                "test other_test ... FAILED\n---- other_test stdout ----\nDriverError(CUDA_ERROR_OUT_OF_MEMORY)\n"
                + ok_lines + "\n" + fail_summary
            )
            self.assertEqual(cl.tests(out)[0], cl.FAULT)

    def test_dry_run_script(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "dry_out"
            r = subprocess.run(
                ["bash", str(HERE / "run_listless_check.sh"), "--dry-run", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("gpu.a2000:1GB", r.stdout)
            self.assertIn("-c gpu.a2000 -c cpu:2 -e 75m", r.stdout)
            for k in range(5):
                self.assertIn(f"A_order_{k}", r.stdout)
                self.assertIn(f"B_order_{k}", r.stdout)
            self.assertFalse(out.exists())

    def test_tank_5_order_rules_unit(self):
        # Verify RULES.md 5-order pressure & fastest rules directly
        # 1. B misses in 1 more order than A, max_b <= max_a + 0.15 -> OPEN
        def eval_tank(p_a, p_b, f_a, f_b):
            broken, open_ = [], []
            def rule(ok, what):
                if ok is not True:
                    (open_ if ok is None else broken).append(what)
            miss_a = [k for k, v in enumerate(p_a) if not v <= cl.TANK_LIMIT_PCT]
            miss_b = [k for k, v in enumerate(p_b) if not v <= cl.TANK_LIMIT_PCT]
            max_a, max_b = max(p_a), max(p_b)
            if miss_b:
                if len(miss_b) >= len(miss_a) + 2 or max_b > max_a + cl.TANK_PRESSURE_MARGIN_PP:
                    rule(False, "pressure rejected")
                elif len(miss_b) == len(miss_a) + 1:
                    rule(None, "pressure open")
            worst_fa, worst_fb = max(f_a), max(f_b)
            if worst_fa <= cl.TANK_FASTEST_LIMIT_MM_S:
                rule(worst_fb <= cl.TANK_FASTEST_LIMIT_MM_S, "fastest rejected")
            else:
                rule(worst_fb <= worst_fa + cl.TANK_FASTEST_SCATTER_MM_S, "fastest scatter rejected")
            return broken, open_

        # All pass
        self.assertEqual(eval_tank([1.5]*5, [1.6]*5, [5.0]*5, [6.0]*5), ([], []))
        # B misses 1 more order within 0.15 pp -> open
        self.assertEqual(eval_tank([1.95]*5, [1.9, 1.9, 1.9, 1.9, 2.05], [5.0]*5, [6.0]*5), ([], ["pressure open"]))
        # B misses 1 more order > max(A)+0.15 pp -> rejected
        self.assertEqual(eval_tank([1.95]*5, [1.9, 1.9, 1.9, 1.9, 2.15], [5.0]*5, [6.0]*5), (["pressure rejected"], []))
        # B misses 2 more orders -> rejected
        self.assertEqual(eval_tank([1.95]*5, [1.9, 1.9, 1.9, 2.01, 2.02], [5.0]*5, [6.0]*5), (["pressure rejected"], []))
        # A passes fastest, B exceeds 9.9 -> rejected
        self.assertEqual(eval_tank([1.5]*5, [1.5]*5, [8.0]*5, [10.0]*5), (["fastest rejected"], []))
        # A has known failure (25.0 mm/s), B <= 45.4 -> pass; B > 45.4 -> rejected
        self.assertEqual(eval_tank([1.5]*5, [1.5]*5, [25.0]*5, [45.0]*5), ([], []))
        self.assertEqual(eval_tank([1.5]*5, [1.5]*5, [25.0]*5, [46.0]*5), (["fastest scatter rejected"], []))

    def test_gpu_h_per_s_reads_scene_speed(self):
        q = {
            "is": "whole",
            "unfit": [],
            "leg": {
                "record": {"scene": {"dt_s": 6.818181818181818e-6}},
                "speed": {"steps": 400, "loop_s": 8.352414284},
            },
        }
        val = cl.gpu_h_per_s(q)
        self.assertIsNotNone(val)
        self.assertAlmostEqual(val, 0.8507, places=3)


if __name__ == "__main__":
    unittest.main()
