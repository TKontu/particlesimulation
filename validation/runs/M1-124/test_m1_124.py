#!/usr/bin/env python3
"""Offline unittest suite for M1-124 budget & pre-committed verification harness (R26/A135).

Authorship: LLM-built (R26/A135), not expert-reviewed.
100% stdlib Python, zero GPU required.

Run: python3 -I -m unittest discover -s validation/runs/M1-124 -p "test_*.py" -v
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import verify_m1_124 as v124  # noqa: E402


def make_passing_payload() -> dict:
    """Return a minimal valid payload passing all 8 M1-124 RULES.md gates."""
    return {
        "code_revision": "0123456789abcdef0123456789abcdef01234567",
        "gate1_host_lint": {
            "cargo_test_workspace_passed": True,
            "cargo_deny_licenses_passed": True,
            "warnings": 0,
        },
        "gate2_ptx_spill": {
            "total_kernels": 222,
            "spill_offending_count": 0,
        },
        "gate3_gpu_tests": {
            "cargo_test_gpu_passed": True,
            "instanced_bodies_gt_64_passed": True,
            "compound_kinematics_pure_rolling_passed": True,
            "multi_inlet_outlet_ledger_passed": True,
            "checkpoint_resume_bit_identity_passed": True,
            "sparse_casing_containment_passed": True,
            "skipped_regressions": 0,
        },
        "gate4_tier_a_single_srb": {
            "acceptance_pass": True,
            "ledger_closes_every_step": True,
            "housing_inside": 0,
            "runaways_pct": 0.05,
            "peak_vram_mib": 912.0,
            "w33_inflow_l_min": 2.0,
            "inboard_return_l_min": 0.85,
            "drain_return_l_min": 1.12,
        },
        "gate5_tier_b_full_casing": {
            "acceptance_pass": True,
            "ledger_closes_every_step": True,
            "housing_inside": 0,
            "runaways_pct": 0.12,
            "peak_vram_mib": 1980.0,
            "holdup_curve_recorded": True,
            "inflow_outflow_curve_recorded": True,
        },
        "gate6_steady_state_non_flooding": {
            "q_in_total_l_min": 4.0,
            "q_out_steady_l_min": 3.88,
            "h_oil_max_m": 0.180,
            "h_oil_max_observed_m": 0.112,
            "flooding_flagged": False,
            "holdup_drift_bounded": True,
        },
        "gate7_provenance_conservation": {
            "initial_sump": 920000,
            "emitted_in_l": 45000,
            "emitted_in_r": 45000,
            "excluded": 100,
            "active_by_source": {
                "initial_sump": 850000,
                "in_l": 35000,
                "in_r": 36000,
            },
            "drained_by_source": {
                "initial_sump": 69900,
                "in_l": 10000,
                "in_r": 9000,
            },
        },
        "gate8_audit_visuals": {
            "geometry_basis": "standing_defaults_m1_113",
            "summary_md_present": True,
            "axial_rz_slices": ["validation/runs/M1-124/slices_tier_b_axial_rz.png"],
            "radial_xy_slices": ["validation/runs/M1-124/slices_tier_b_radial_xy.png"],
            "raw_sha256_manifest": [
                {
                    "relative_path": "tier_b_casing_2p0mm/leg05_state.bin",
                    "size_bytes": 262144,
                    "sha256": "a" * 64,
                }
            ],
        },
    }


class TestM1124BudgetAndKinematics(unittest.TestCase):
    def test_live_budget_fits_a2000_and_matches_committed_json(self) -> None:
        budget = v124.compute_budget(REPO_ROOT)
        serialized = json.dumps(budget, indent=2, sort_keys=True) + "\n"

        # Zero worktree path leaks anywhere in serialized JSON
        self.assertNotIn("/work/", serialized)
        self.assertNotIn("m1-124-offline-prep", serialized)

        # Tier A (1.0 mm) and Tier B (2.0 mm, 1.5 mm) must fit inside RTX A2000 12,288 MiB
        for key in (
            "tier_a_single_srb_1p0mm",
            "tier_b_full_casing_2p0mm",
            "tier_b_full_casing_1p5mm",
        ):
            sc = budget["scenarios"][key]
            self.assertTrue(sc["fits_a2000_12gb"], f"{key} should fit A2000 12 GB")
            self.assertLess(sc["estimated_peak_vram_mib"], v124.A2000_VRAM_MIB)
            self.assertGreater(sc["speedup_vs_m113_basis"], 5.0)
            self.assertGreater(sc["a2000_vram_headroom_mib"], 0.0)

        # Verify committed preflight_budget.json matches live --budget output byte-for-byte
        committed = (HERE / "preflight_budget.json").read_text(encoding="utf-8")
        self.assertEqual(serialized, committed)

    def test_pure_rolling_srb_compound_kinematics(self) -> None:
        p = v124.load_baseline_params(REPO_ROOT)
        srb = v124.srb_geometry_and_kinematics(p)
        self.assertLess(srb["v_outer_slip_residual_m_s"], 1e-12)
        self.assertLess(srb["v_inner_slip_residual_m_s"], 1e-12)
        self.assertEqual(int(srb["total_rollers_both_bearings"]), 72)
        self.assertGreater(int(srb["total_moving_bodies_full_casing"]), 64)

    def test_dry_run_cli_lists_all_8_gates(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(HERE / "verify_m1_124.py"), "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for idx in range(1, 9):
            self.assertIn(f"Gate {idx}", proc.stdout)


class TestM1124EvaluateGates(unittest.TestCase):
    def test_evaluate_pass_all_gates(self) -> None:
        res = v124.evaluate_gates(make_passing_payload())
        self.assertEqual(res["verdict"], "pass_m1_124")
        self.assertEqual(res["failing_gates"], [])
        self.assertEqual(res["geometry_basis"], "standing_defaults_m1_113")

    def test_gate1_host_lint_fail_branches(self) -> None:
        for mut in (
            lambda d: d["gate1_host_lint"].__setitem__("cargo_test_workspace_passed", False),
            lambda d: d["gate1_host_lint"].__setitem__("cargo_deny_licenses_passed", False),
            lambda d: d["gate1_host_lint"].__setitem__("warnings", 1),
            lambda d: d["gate1_host_lint"].__setitem__("warnings", False),
        ):
            payload = make_passing_payload()
            mut(payload)
            res = v124.evaluate_gates(payload)
            self.assertEqual(res["verdict"], "fail_m1_124")
            self.assertIn("gate1_host_lint", res["failing_gates"])

    def test_gate2_ptx_spill_fail(self) -> None:
        payload = make_passing_payload()
        payload["gate2_ptx_spill"]["spill_offending_count"] = 1
        res = v124.evaluate_gates(payload)
        self.assertEqual(res["verdict"], "fail_m1_124")
        self.assertIn("gate2_ptx_spill", res["failing_gates"])

    def test_gate3_gpu_tests_fail(self) -> None:
        for field, bad_val in (
            ("cargo_test_gpu_passed", False),
            ("instanced_bodies_gt_64_passed", False),
            ("compound_kinematics_pure_rolling_passed", False),
            ("multi_inlet_outlet_ledger_passed", False),
            ("checkpoint_resume_bit_identity_passed", False),
            ("sparse_casing_containment_passed", False),
            ("skipped_regressions", 1),
        ):
            payload = make_passing_payload()
            payload["gate3_gpu_tests"][field] = bad_val
            res = v124.evaluate_gates(payload)
            self.assertEqual(res["verdict"], "fail_m1_124")
            self.assertIn("gate3_gpu_tests", res["failing_gates"])

    def test_gate4_tier_a_fail_branches(self) -> None:
        for field, bad_val in (
            ("acceptance_pass", False),
            ("ledger_closes_every_step", False),
            ("housing_inside", 1),
            ("runaways_pct", 1.05),
            ("peak_vram_mib", 12289.0),
            ("w33_inflow_l_min", 0.0),
            ("peak_vram_mib", float("nan")),
            ("runaways_pct", float("inf")),
        ):
            payload = make_passing_payload()
            payload["gate4_tier_a_single_srb"][field] = bad_val
            res = v124.evaluate_gates(payload)
            self.assertEqual(res["verdict"], "fail_m1_124")
            self.assertIn("gate4_tier_a_single_srb", res["failing_gates"])

    def test_gate5_tier_b_fail_branches(self) -> None:
        for field, bad_val in (
            ("acceptance_pass", False),
            ("ledger_closes_every_step", False),
            ("housing_inside", 2),
            ("runaways_pct", 1.5),
            ("peak_vram_mib", 13000.0),
            ("holdup_curve_recorded", False),
            ("inflow_outflow_curve_recorded", False),
        ):
            payload = make_passing_payload()
            payload["gate5_tier_b_full_casing"][field] = bad_val
            res = v124.evaluate_gates(payload)
            self.assertEqual(res["verdict"], "fail_m1_124")
            self.assertIn("gate5_tier_b_full_casing", res["failing_gates"])

    def test_gate6_steady_state_and_flooding_fail_branches(self) -> None:
        # Flooding: h_oil_max_observed_m > h_oil_max_m
        p_flood = make_passing_payload()
        p_flood["gate6_steady_state_non_flooding"]["h_oil_max_observed_m"] = 0.185
        res = v124.evaluate_gates(p_flood)
        self.assertEqual(res["verdict"], "fail_m1_124")
        self.assertIn("gate6_steady_state_non_flooding", res["failing_gates"])

        # Flooding flag set
        p_flag = make_passing_payload()
        p_flag["gate6_steady_state_non_flooding"]["flooding_flagged"] = True
        res = v124.evaluate_gates(p_flag)
        self.assertIn("gate6_steady_state_non_flooding", res["failing_gates"])

        # Steady-state flow imbalance > 10%
        p_imbal = make_passing_payload()
        p_imbal["gate6_steady_state_non_flooding"]["q_out_steady_l_min"] = 3.50  # 12.5% imbalance
        res = v124.evaluate_gates(p_imbal)
        self.assertIn("gate6_steady_state_non_flooding", res["failing_gates"])

        # NaN rejection
        p_nan = make_passing_payload()
        p_nan["gate6_steady_state_non_flooding"]["q_out_steady_l_min"] = math.nan
        res = v124.evaluate_gates(p_nan)
        self.assertIn("gate6_steady_state_non_flooding", res["failing_gates"])

    def test_gate7_provenance_conservation_fail_branches(self) -> None:
        # Off by 1 particle
        p_mismatch = make_passing_payload()
        p_mismatch["gate7_provenance_conservation"]["drained_by_source"]["in_l"] += 1
        res = v124.evaluate_gates(p_mismatch)
        self.assertEqual(res["verdict"], "fail_m1_124")
        self.assertIn("gate7_provenance_conservation", res["failing_gates"])

        # Per-source overflow while total happens to match
        p_overflow = make_passing_payload()
        p_overflow["gate7_provenance_conservation"]["active_by_source"]["in_l"] += 5000
        p_overflow["gate7_provenance_conservation"]["active_by_source"]["initial_sump"] -= 5000
        res = v124.evaluate_gates(p_overflow)
        self.assertIn("gate7_provenance_conservation", res["failing_gates"])

    def test_gate8_audit_visuals_fail_branches(self) -> None:
        # Missing axial r-z slice
        p_no_rz = make_passing_payload()
        p_no_rz["gate8_audit_visuals"]["axial_rz_slices"] = []
        self.assertIn("gate8_audit_visuals", v124.evaluate_gates(p_no_rz)["failing_gates"])

        # Missing radial x-y slice
        p_no_xy = make_passing_payload()
        p_no_xy["gate8_audit_visuals"]["radial_xy_slices"] = []
        self.assertIn("gate8_audit_visuals", v124.evaluate_gates(p_no_xy)["failing_gates"])

        # Invalid geometry_basis
        p_basis = make_passing_payload()
        p_basis["gate8_audit_visuals"]["geometry_basis"] = "unverified"
        self.assertIn("gate8_audit_visuals", v124.evaluate_gates(p_basis)["failing_gates"])

        # Worktree path leak in slice path
        p_leak = make_passing_payload()
        p_leak["gate8_audit_visuals"]["axial_rz_slices"] = ["/work/particlesimulation-m1-124-offline-prep/a.png"]
        self.assertIn("gate8_audit_visuals", v124.evaluate_gates(p_leak)["failing_gates"])

        # Invalid SHA-256 manifest
        p_sha = make_passing_payload()
        p_sha["gate8_audit_visuals"]["raw_sha256_manifest"][0]["sha256"] = "not-a-sha"
        self.assertIn("gate8_audit_visuals", v124.evaluate_gates(p_sha)["failing_gates"])

    def test_sha256_manifest_threshold_and_deterministic_evaluate_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            raw_dir = root / "raw"
            raw_dir.mkdir()
            # Small file (<= 100 kB) must NOT appear in manifest
            small = raw_dir / "small.txt"
            small.write_bytes(b"x" * 1024)
            # Large file (> 100 kB) MUST appear in manifest with exact SHA-256
            large_data = b"M1-124-raw-state" * 8000  # 128,000 bytes > 102,400
            large = raw_dir / "tier_b" / "state_001.bin"
            large.parent.mkdir()
            large.write_bytes(large_data)
            expected_sha = hashlib.sha256(large_data).hexdigest()

            manifest = v124.build_raw_sha256_manifest(raw_dir)
            self.assertEqual(len(manifest), 1)
            self.assertEqual(manifest[0]["relative_path"], "tier_b/state_001.bin")
            self.assertEqual(manifest[0]["size_bytes"], len(large_data))
            self.assertEqual(manifest[0]["sha256"], expected_sha)

            # Run CLI --evaluate twice into two output dirs and confirm byte-identical result.json
            payload = make_passing_payload()
            payload["gate8_audit_visuals"].pop("raw_sha256_manifest")
            in_json = root / "input.json"
            in_json.write_text(json.dumps(payload), encoding="utf-8")

            out1 = root / "out1"
            out2 = root / "out2"
            for out_dir in (out1, out2):
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        str(HERE / "verify_m1_124.py"),
                        "--evaluate",
                        "--input",
                        str(in_json),
                        "--raw-dir",
                        str(raw_dir),
                        "--out-dir",
                        str(out_dir),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)

            b1 = (out1 / "result.json").read_bytes()
            b2 = (out2 / "result.json").read_bytes()
            self.assertEqual(b1, b2)
            parsed = json.loads(b1.decode("utf-8"))
            self.assertEqual(parsed["verdict"], "pass_m1_124")
            self.assertEqual(parsed["raw_sha256_manifest"][0]["sha256"], expected_sha)

            # Confirm CLI returns exit code 1 on failing payload
            bad_payload = copy.deepcopy(payload)
            bad_payload["gate6_steady_state_non_flooding"]["flooding_flagged"] = True
            bad_in = root / "bad_input.json"
            bad_in.write_text(json.dumps(bad_payload), encoding="utf-8")
            proc_fail = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(HERE / "verify_m1_124.py"),
                    "--evaluate",
                    "--input",
                    str(bad_in),
                    "--raw-dir",
                    str(raw_dir),
                    "--out-dir",
                    str(root / "out_fail"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)


if __name__ == "__main__":
    unittest.main()
