#!/usr/bin/env python3
"""Offline unit test suite for M1-123 flag audit and verification harness (R26/A134).

Authorship: LLM-built (R26/A134), not expert-reviewed. Zero GPU required.
"""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audit_flags  # noqa: E402
import verify_m1_123  # noqa: E402


CLEAN_PTXAS_SAMPLE = """\
### PTX_FILE: listless_slim.ptx
ptxas info    : 0 bytes gmem
ptxas info    : Compiling entry function 'ps_listless_rates_nodrho_slim_f32_m_v0_t0_np' for 'sm_86'
ptxas info    : Function properties for ps_listless_rates_nodrho_slim_f32_m_v0_t0_np
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 62 registers, 480 bytes cmem[0]
ptxas info    : Compiling entry function 'ps_listless_shift_map_slim_f32_np' for 'sm_86'
ptxas info    : Function properties for ps_listless_shift_map_slim_f32_np
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 58 registers, 440 bytes cmem[0]
"""

SPILL_PTXAS_SAMPLE = """\
### PTX_FILE: wall_map_fast.ptx
ptxas info    : Compiling entry function 'ps_wall_map_rates_multi_f32_111' for 'sm_86'
ptxas info    : Function properties for ps_wall_map_rates_multi_f32_111
    0 bytes stack frame, 16 bytes spill stores, 12 bytes spill loads
ptxas info    : Used 80 registers, 2064 bytes cmem[0]
"""

STACK_PTXAS_SAMPLE = """\
### PTX_FILE: wcsph.ptx
ptxas info    : Compiling entry function 'ps_wcsph_rates' for 'sm_86'
ptxas info    : Function properties for ps_wcsph_rates
    8 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 72 registers, 512 bytes cmem[0]
"""


def make_passing_eval_payload() -> dict:
    return {
        "code_revision": "deadbeef1234567890",
        "gate1_host_lint": {
            "cargo_test_workspace_passed": True,
            "clippy_warnings": 0,
            "cargo_deny_licenses_passed": True,
            "flag_audit_check_passed": True,
        },
        "gate2_ptx_spill": {
            "total_kernels": 120,
            "offending_count": 0,
            "max_registers": 80,
        },
        "gate3_gpu_tests": {
            "cargo_test_gpu_passed": True,
            "skipped_regressions": 0,
        },
        "gate4_mixed_2mm": {
            "gpu_h_per_s": 0.22601,
            "repeat_noise_pct": 0.98,
            "delta_torque_pct": 0.00,
            "peak_vram_mib": 612.0,
            "ledger_closes": True,
            "zero_with_overrides": True,
        },
        "gate5_small_set_full": {
            "passing_checks": 39,
            "fails_new": 0,
            "new_early_stops": 0,
            "ring_2mm": "3/3",
            "tank_h40": "3/3",
            "rest_edges_4mm_passed": True,
        },
        "gate6_m1_036_parity": {
            "op11_2mm": {
                "health_pass": True,
                "deep_inside": 0,
                "guard_impulse_ratio": 0.0264,
                "p_total_w": 52.22,
            },
            "op11_15mm": {
                "health_pass": True,
                "deep_inside": 0,
                "guard_impulse_ratio": 0.0214,
                "p_total_w": 68.89,
            },
        },
        "gate7_m1_035_parity": {
            "baseline_locked": True,
            "parity_passed": True,
            "ledger_closes": True,
            "deep_inside": 0,
        },
        "gate8_audit_visuals": {
            "raw_sha256_manifest": [
                {
                    "relative_path": "m1_036_parity/op11_15mm_rec.json",
                    "size_bytes": 450000,
                    "sha256": "a" * 64,
                }
            ],
            "inline_2d_slices": ["validation/runs/M1-123/slices_op11_15mm_default.png"],
            "decision_0038_recorded": True,
        },
    }


class TestFlagAudit(unittest.TestCase):
    def test_live_wcsph_params_100_percent_covered(self) -> None:
        ok, errors, by_class = audit_flags.check_audit()
        self.assertTrue(ok, f"Live flag audit failed: {errors}")
        parsed = audit_flags.parse_wcsph_params()
        self.assertEqual(sum(by_class.values()), len(parsed))
        self.assertEqual(len(parsed), 45)
        self.assertEqual(by_class["RETIRE_DEAD"], 0)
        self.assertEqual(by_class["MERGE_DUPLICATE"], 0)
        for cls in ("CORE_PARAM", "PROMOTE_DEFAULT", "KEEP_OPT_IN"):
            self.assertGreater(by_class[cls], 0, f"Expected non-zero count for {cls}")

    def test_flag_audit_json_under_100kb(self) -> None:
        size = audit_flags.DEFAULT_AUDIT_JSON.stat().st_size
        self.assertLess(size, 100 * 1024, f"flag_audit.json ({size} B) exceeds 100 kB git limit")

    def test_tampered_audit_fails_loudly(self) -> None:
        raw = json.loads(audit_flags.DEFAULT_AUDIT_JSON.read_text(encoding="utf-8"))
        raw["fields"].pop()
        with tempfile.TemporaryDirectory() as td:
            bad_json = pathlib.Path(td) / "bad_audit.json"
            bad_json.write_text(json.dumps(raw), encoding="utf-8")
            ok, errors, _ = audit_flags.check_audit(audit_json_path=bad_json)
            self.assertFalse(ok)
            self.assertTrue(any("missing from flag_audit.json" in e for e in errors))


class TestDryRun(unittest.TestCase):
    def test_dry_run_cli_exits_zero_and_lists_all_gates(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(HERE / "verify_m1_123.py"), "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        for needle in (
            "Gate 1",
            "Gate 2",
            "Gate 3",
            "Gate 4",
            "Gate 5",
            "Gate 6",
            "Gate 7",
            "Gate 8",
            "cargo clippy",
            "ptxas -v",
            "mixed_2mm",
            "run.py full",
            "M1-036",
            "M1-035",
            "SHA-256",
        ):
            self.assertIn(needle, out, f"Dry-run output missing '{needle}'")


class TestPtxasParser(unittest.TestCase):
    def test_clean_ptxas_output_passes(self) -> None:
        stats = verify_m1_123.parse_ptxas_output(CLEAN_PTXAS_SAMPLE)
        self.assertEqual(len(stats), 2)
        self.assertEqual(stats[0].ptx_file, "listless_slim.ptx")
        self.assertEqual(stats[0].registers, 62)
        self.assertFalse(any(s.has_spill_or_stack for s in stats))

        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "clean.log"
            log.write_text(CLEAN_PTXAS_SAMPLE, encoding="utf-8")
            rep = verify_m1_123.check_ptx_spill(log)
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["offending_count"], 0)
            self.assertEqual(rep["max_registers"], 62)

    def test_spill_stores_and_loads_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "spill.log"
            log.write_text(SPILL_PTXAS_SAMPLE, encoding="utf-8")
            rep = verify_m1_123.check_ptx_spill(log)
            self.assertFalse(rep["passed"])
            self.assertEqual(rep["offending_count"], 1)
            self.assertEqual(rep["offenders"][0]["spill_stores_bytes"], 16)
            self.assertEqual(rep["offenders"][0]["spill_loads_bytes"], 12)
            rc = verify_m1_123.main(["--check-ptx-spill", str(log)])
            self.assertEqual(rc, 1)

    def test_stack_frame_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "stack.log"
            log.write_text(STACK_PTXAS_SAMPLE, encoding="utf-8")
            rep = verify_m1_123.check_ptx_spill(log)
            self.assertFalse(rep["passed"])
            self.assertEqual(rep["offenders"][0]["stack_frame_bytes"], 8)


class TestVerdictEvaluation(unittest.TestCase):
    def test_all_gates_pass(self) -> None:
        res = verify_m1_123.evaluate_gates(make_passing_eval_payload())
        self.assertEqual(res["verdict"], "pass_m1_123")
        self.assertEqual(res["failing_gates"], [])

    def test_individual_fail_branches(self) -> None:
        cases = [
            ("clippy_warnings", ["gate1_host_lint", "clippy_warnings"], 1, "gate1_host_lint"),
            ("ptx_spill", ["gate2_ptx_spill", "offending_count"], 1, "gate2_ptx_spill"),
            ("gpu_skipped", ["gate3_gpu_tests", "skipped_regressions"], 1, "gate3_gpu_tests"),
            ("speed_slow", ["gate4_mixed_2mm", "gpu_h_per_s"], 0.2501, "gate4_mixed_2mm"),
            ("noise_high", ["gate4_mixed_2mm", "repeat_noise_pct"], 2.1, "gate4_mixed_2mm"),
            ("torque_drift", ["gate4_mixed_2mm", "delta_torque_pct"], 0.15, "gate4_mixed_2mm"),
            ("vram_high", ["gate4_mixed_2mm", "peak_vram_mib"], 1250.0, "gate4_mixed_2mm"),
            ("small_set_lt39", ["gate5_small_set_full", "passing_checks"], 38, "gate5_small_set_full"),
            ("small_set_fails_new", ["gate5_small_set_full", "fails_new"], 1, "gate5_small_set_full"),
            ("m1_036_power_drift", ["gate6_m1_036_parity", "op11_15mm", "p_total_w"], 71.0, "gate6_m1_036_parity"),
            ("m1_036_guard_ratio", ["gate6_m1_036_parity", "op11_2mm", "guard_impulse_ratio"], 0.06, "gate6_m1_036_parity"),
            ("m1_035_unlocked", ["gate7_m1_035_parity", "baseline_locked"], False, "gate7_m1_035_parity"),
            ("missing_manifest", ["gate8_audit_visuals", "raw_sha256_manifest"], [], "gate8_audit_visuals"),
        ]
        for label, key_path, bad_val, expected_gate in cases:
            with self.subTest(case=label):
                payload = copy.deepcopy(make_passing_eval_payload())
                cur = payload
                for k in key_path[:-1]:
                    cur = cur[k]
                cur[key_path[-1]] = bad_val
                res = verify_m1_123.evaluate_gates(payload)
                self.assertEqual(res["verdict"], "fail_m1_123")
                self.assertEqual(res["failing_gates"], [expected_gate])


class TestManifestAndDeterminism(unittest.TestCase):
    def test_sha256_manifest_and_deterministic_evaluate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            raw_dir = root / "raw"
            raw_dir.mkdir()
            small = raw_dir / "small.json"
            small.write_bytes(b"x" * 1024)
            big_bytes = b"M1-123-RAW-DATA-" * 8000  # 128,000 B > 100 kB
            big = raw_dir / "sub" / "state.bin"
            big.parent.mkdir()
            big.write_bytes(big_bytes)

            manifest = verify_m1_123.build_raw_sha256_manifest(raw_dir)
            self.assertEqual(len(manifest), 1)
            self.assertEqual(manifest[0]["relative_path"], "sub/state.bin")
            self.assertEqual(manifest[0]["size_bytes"], len(big_bytes))
            self.assertEqual(manifest[0]["sha256"], hashlib.sha256(big_bytes).hexdigest())

            inp = root / "in.json"
            inp.write_text(json.dumps(make_passing_eval_payload()), encoding="utf-8")
            out1 = root / "out1"
            out2 = root / "out2"
            rc1 = verify_m1_123.main(["--evaluate", "--input", str(inp), "--raw-dir", str(raw_dir), "--out-dir", str(out1)])
            rc2 = verify_m1_123.main(["--evaluate", "--input", str(inp), "--raw-dir", str(raw_dir), "--out-dir", str(out2)])
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            b1 = (out1 / "result.json").read_bytes()
            b2 = (out2 / "result.json").read_bytes()
            self.assertEqual(b1, b2, "result.json must be byte-identical across runs")


if __name__ == "__main__":
    unittest.main()
