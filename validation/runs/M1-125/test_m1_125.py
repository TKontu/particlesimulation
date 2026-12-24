#!/usr/bin/env python3
"""Offline unittest suite for M1-125 oil/bearing preflight & verification harness (R26/A136).

Authorship: LLM-built (R26/A136), not expert-reviewed.
100% stdlib Python, zero GPU required.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -I -m unittest discover -s validation/runs/M1-125 -p "test_*.py" -v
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

import verify_m1_125 as v125  # noqa: E402


def make_passing_payload() -> dict:
    """Return a minimal valid payload passing all 8 M1-125 RULES.md gates."""
    oil_40 = v125.eval_preset("ISO_VG_100", 40.0 + v125.KELVIN_OFFSET)
    oil_80 = v125.eval_preset("ISO_VG_100", 80.0 + v125.KELVIN_OFFSET)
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
        "gate3_oil_library": {
            "presets_verified": list(v125.REQUIRED_PRESET_NAMES),
            "walther_anchor_max_rel_err": 1.0e-14,
            "vft_anchor_max_rel_err": 5.0e-4,
            "strictly_monotone_nu_decreases": True,
            "invalid_inputs_rejected_loudly": True,
            "run_record_material_realized_complete": True,
        },
        "gate4_bearing_ode_conservation": {
            "max_mass_ledger_err_kg": 1.0e-15,
            "max_particle_ledger_err": 0,
            "analytic_steady_rel_err": 0.00104,
            "saturation_bound_ok": True,
            "checkpoint_resume_bit_identical": True,
        },
        "gate5_gpu_tests": {
            "cargo_test_gpu_passed": True,
            "bearing_conservation_gpu_passed": True,
            "checkpoint_restart_gpu_passed": True,
            "oil_material_init_gpu_passed": True,
            "skipped_regressions": 0,
        },
        "gate6_wired_target_casing": {
            "acceptance_pass": True,
            "ledger_closes_every_step": True,
            "housing_inside": 0,
            "runaways_pct": 0.08,
            "peak_vram_mib": 1020.0,
            "steady_holdup_m3": 1.85e-4,
            "q_in_bearing_m3_s": 3.33e-5,
            "q_out_bearing_m3_s": 3.21e-5,
        },
        "gate7_temp_viscosity_sensitivity": {
            "preset": "ISO_VG_100",
            "run_40c": {
                "acceptance_pass": True,
                "ledger_closes_every_step": True,
                "housing_inside": 0,
                "runaways_pct": 0.08,
                "peak_vram_mib": 1020.0,
                "temperature_c": 40.0,
                "realized_nu_m2_s": oil_40["nu_m2_s"],
                "drag_torque_nm": 1.45,
                "steady_holdup_m3": 1.85e-4,
                "drain_rate_m3_s": 5.90e-5,
            },
            "run_80c": {
                "acceptance_pass": True,
                "ledger_closes_every_step": True,
                "housing_inside": 0,
                "runaways_pct": 0.06,
                "peak_vram_mib": 1018.0,
                "temperature_c": 80.0,
                "realized_nu_m2_s": oil_80["nu_m2_s"],
                "drag_torque_nm": 0.92,
                "steady_holdup_m3": 1.24e-4,
                "drain_rate_m3_s": 6.45e-5,
            },
        },
        "gate8_audit_visuals": {
            "m1_075_non_proprietary_verified": True,
            "summary_md_present": True,
            "slices_40c": ["validation/runs/M1-125/slices_casing_40c_yz.png"],
            "slices_80c": ["validation/runs/M1-125/slices_casing_80c_yz.png"],
            "raw_sha256_manifest": [
                {
                    "relative_path": "casing_2p0mm_40c/state_final.bin",
                    "size_bytes": 262144,
                    "sha256": "a" * 64,
                },
                {
                    "relative_path": "casing_2p0mm_80c/state_final.bin",
                    "size_bytes": 262144,
                    "sha256": "b" * 64,
                },
            ],
        },
    }


class TestM1125PreflightAndModels(unittest.TestCase):
    def test_live_preflight_matches_committed_json_and_a2000_fit(self) -> None:
        preflight = v125.compute_preflight(REPO_ROOT)
        serialized = json.dumps(preflight, indent=2, sort_keys=True) + "\n"

        # Zero worktree path leaks anywhere in serialized JSON
        self.assertNotIn("/work/", serialized)
        self.assertNotIn("m1-125-offline-prep", serialized)

        # All 5 M1-075-clean presets fit & reproduce anchors within < 1e-12
        for name in v125.REQUIRED_PRESET_NAMES:
            p = preflight["oil_presets"][name]
            self.assertTrue(p["m1_075_non_proprietary"])
            self.assertLess(p["anchor_40c_rel_err"], 1e-12)
            self.assertLess(p["anchor_100c_rel_err"], 1e-12)
            self.assertTrue(p["strictly_monotone_nu_decreases"])

        # Target casing 2.0 mm and 1.5 mm fit RTX A2000 12,288 MiB at 40 C and 80 C
        for key in ("tier_b_full_casing_2p0mm", "tier_b_full_casing_1p5mm"):
            sc = preflight["target_casing_dt_and_a2000_budget"][key]
            self.assertTrue(sc["fits_a2000_12gb"])
            self.assertLess(sc["estimated_peak_vram_mib"], v125.A2000_VRAM_MIB)
            for tc in ("40c", "80c"):
                self.assertEqual(sc["iso_vg_100_temperatures"][tc]["dt_limiter"], "acoustic")

        # Bearing ODE preflight passes all invariants
        ode = preflight["bearing_ode_preflight"]["steady_ode_check"]
        sat = preflight["bearing_ode_preflight"]["saturation_clamp_check"]
        self.assertLess(ode["steady_rel_error"], 0.01)
        self.assertLessEqual(ode["max_mass_ledger_err_kg"], 1e-12)
        self.assertEqual(ode["max_particle_ledger_err"], 0)
        self.assertTrue(ode["checkpoint_resume_bit_identical"])
        self.assertTrue(sat["saturation_bound_ok"])

        # Byte-identity with committed oil_presets_preflight.json
        committed = (HERE / "oil_presets_preflight.json").read_text(encoding="utf-8")
        self.assertEqual(serialized, committed)

    def test_walther_d341_accuracy_monotonicity_and_loud_errors(self) -> None:
        a, b = v125.fit_walther_d341(313.15, 100e-6, 373.15, 11.2e-6)
        ev40 = v125.eval_walther_d341(
            313.15, a_walther=a, b_walther=b, rho_ref_kg_m3=885.0, t_ref_k=288.15,
            alpha_rho_per_k=6.5e-4, t_min_k=273.15, t_max_k=413.15
        )
        ev80 = v125.eval_walther_d341(
            353.15, a_walther=a, b_walther=b, rho_ref_kg_m3=885.0, t_ref_k=288.15,
            alpha_rho_per_k=6.5e-4, t_min_k=273.15, t_max_k=413.15
        )
        ev100 = v125.eval_walther_d341(
            373.15, a_walther=a, b_walther=b, rho_ref_kg_m3=885.0, t_ref_k=288.15,
            alpha_rho_per_k=6.5e-4, t_min_k=273.15, t_max_k=413.15
        )
        self.assertAlmostEqual(ev40["nu_m2_s"], 100e-6, delta=1e-15)
        self.assertAlmostEqual(ev100["nu_m2_s"], 11.2e-6, delta=1e-15)
        self.assertGreater(ev40["nu_m2_s"], ev80["nu_m2_s"])
        self.assertGreater(ev80["nu_m2_s"], ev100["nu_m2_s"])

        # Loud rejections: out-of-range, NaN, Inf, inverted anchors
        for bad_t in (250.0, 450.0, math.nan, math.inf, -math.inf):
            with self.assertRaises(ValueError):
                v125.eval_walther_d341(
                    bad_t, a_walther=a, b_walther=b, rho_ref_kg_m3=885.0, t_ref_k=288.15,
                    alpha_rho_per_k=6.5e-4, t_min_k=273.15, t_max_k=413.15
                )
        with self.assertRaises(ValueError):
            v125.fit_walther_d341(373.15, 100e-6, 313.15, 11.2e-6)
        with self.assertRaises(ValueError):
            v125.fit_walther_d341(313.15, 10e-6, 373.15, 20e-6)

    def test_vft_accuracy_monotonicity_and_loud_errors(self) -> None:
        ev40 = v125.eval_vft(
            313.15, a_vft=-14.5, b_vft_k=850.0, t0_k=150.0, rho_ref_kg_m3=885.0,
            t_ref_k=288.15, alpha_rho_per_k=6.5e-4, t_min_k=273.15, t_max_k=413.15
        )
        ev80 = v125.eval_vft(
            353.15, a_vft=-14.5, b_vft_k=850.0, t0_k=150.0, rho_ref_kg_m3=885.0,
            t_ref_k=288.15, alpha_rho_per_k=6.5e-4, t_min_k=273.15, t_max_k=413.15
        )
        self.assertGreater(ev40["nu_m2_s"], ev80["nu_m2_s"])
        self.assertAlmostEqual(ev40["mu_pa_s"], ev40["rho_kg_m3"] * ev40["nu_m2_s"], places=15)

        # Loud rejections: T <= T0, out-of-range, NaN, Inf
        for bad_t in (150.0, 140.0, 260.0, 420.0, math.nan, math.inf):
            with self.assertRaises(ValueError):
                v125.eval_vft(
                    bad_t, a_vft=-14.5, b_vft_k=850.0, t0_k=150.0, rho_ref_kg_m3=885.0,
                    t_ref_k=288.15, alpha_rho_per_k=6.5e-4, t_min_k=273.15, t_max_k=413.15
                )

    def test_bearing_ode_conservation_saturation_and_checkpoint_parity(self) -> None:
        res = v125.run_bearing_ode_preflight()
        ode = res["steady_ode_check"]
        sat = res["saturation_clamp_check"]
        self.assertLess(ode["steady_rel_error"], 0.005)
        self.assertLessEqual(ode["max_mass_ledger_err_kg"], 1e-12)
        self.assertEqual(ode["max_particle_ledger_err"], 0)
        self.assertTrue(ode["capacity_bound_ok"])
        self.assertTrue(ode["checkpoint_resume_bit_identical"])
        self.assertEqual(sum(ode["outflow_by_exit"]), ode["outflow_particles"])

        self.assertGreater(sat["saturated_steps"], 0)
        self.assertGreater(sat["bypassed_particles"], 0)
        self.assertLessEqual(sat["peak_hold_up_m3"], sat["capacity_m3"] + sat["particle_vol_m3"])
        self.assertEqual(sat["max_particle_ledger_err"], 0)
        self.assertLessEqual(sat["max_mass_ledger_err_kg"], 1e-12)

    def test_dry_run_cli_lists_all_8_gates(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(HERE / "verify_m1_125.py"), "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for i in range(1, 9):
            self.assertIn(f"Gate {i}", proc.stdout)


class TestM1125EvaluateGates(unittest.TestCase):
    def test_all_gates_pass(self) -> None:
        res = v125.evaluate_m1_125(make_passing_payload())
        self.assertEqual(res["verdict"], "pass_m1_125")
        self.assertEqual(res["failing_gates"], [])
        self.assertTrue(res["m1_075_non_proprietary_verified"])

    def test_gate1_failures(self) -> None:
        for mut in (
            lambda p: p["gate1_host_lint"].update(cargo_test_workspace_passed=False),
            lambda p: p["gate1_host_lint"].update(cargo_deny_licenses_passed=False),
            lambda p: p["gate1_host_lint"].update(warnings=1),
        ):
            payload = make_passing_payload()
            mut(payload)
            res = v125.evaluate_m1_125(payload)
            self.assertEqual(res["verdict"], "fail_m1_125")
            self.assertIn("gate1_host_lint", res["failing_gates"])

    def test_gate2_ptx_spill_failure(self) -> None:
        payload = make_passing_payload()
        payload["gate2_ptx_spill"]["spill_offending_count"] = 1
        res = v125.evaluate_m1_125(payload)
        self.assertEqual(res["verdict"], "fail_m1_125")
        self.assertIn("gate2_ptx_spill", res["failing_gates"])

    def test_gate3_oil_library_failures(self) -> None:
        for mut in (
            lambda p: p["gate3_oil_library"].update(walther_anchor_max_rel_err=0.02),
            lambda p: p["gate3_oil_library"].update(vft_anchor_max_rel_err=0.015),
            lambda p: p["gate3_oil_library"].update(strictly_monotone_nu_decreases=False),
            lambda p: p["gate3_oil_library"].update(invalid_inputs_rejected_loudly=False),
            lambda p: p["gate3_oil_library"].update(presets_verified=["ISO_VG_32"]),
            lambda p: p["gate3_oil_library"].update(walther_anchor_max_rel_err=float("nan")),
        ):
            payload = make_passing_payload()
            mut(payload)
            res = v125.evaluate_m1_125(payload)
            self.assertEqual(res["verdict"], "fail_m1_125")
            self.assertIn("gate3_oil_library", res["failing_gates"])

    def test_gate4_bearing_ode_and_conservation_failures(self) -> None:
        for mut in (
            lambda p: p["gate4_bearing_ode_conservation"].update(max_mass_ledger_err_kg=1e-11),
            lambda p: p["gate4_bearing_ode_conservation"].update(max_particle_ledger_err=1),
            lambda p: p["gate4_bearing_ode_conservation"].update(analytic_steady_rel_err=0.025),
            lambda p: p["gate4_bearing_ode_conservation"].update(saturation_bound_ok=False),
            lambda p: p["gate4_bearing_ode_conservation"].update(checkpoint_resume_bit_identical=False),
        ):
            payload = make_passing_payload()
            mut(payload)
            res = v125.evaluate_m1_125(payload)
            self.assertEqual(res["verdict"], "fail_m1_125")
            self.assertIn("gate4_bearing_ode_conservation", res["failing_gates"])

    def test_gate5_gpu_tests_failures(self) -> None:
        for mut in (
            lambda p: p["gate5_gpu_tests"].update(cargo_test_gpu_passed=False),
            lambda p: p["gate5_gpu_tests"].update(skipped_regressions=1),
            lambda p: p["gate5_gpu_tests"].update(checkpoint_restart_gpu_passed=False),
        ):
            payload = make_passing_payload()
            mut(payload)
            res = v125.evaluate_m1_125(payload)
            self.assertEqual(res["verdict"], "fail_m1_125")
            self.assertIn("gate5_gpu_tests", res["failing_gates"])

    def test_gate6_wired_target_casing_failures(self) -> None:
        for mut in (
            lambda p: p["gate6_wired_target_casing"].update(housing_inside=1),
            lambda p: p["gate6_wired_target_casing"].update(peak_vram_mib=13000.0),
            lambda p: p["gate6_wired_target_casing"].update(steady_holdup_m3=0.0),
            lambda p: p["gate6_wired_target_casing"].update(q_out_bearing_m3_s=2.0e-5),
            lambda p: p["gate6_wired_target_casing"].update(runaways_pct=float("inf")),
        ):
            payload = make_passing_payload()
            mut(payload)
            res = v125.evaluate_m1_125(payload)
            self.assertEqual(res["verdict"], "fail_m1_125")
            self.assertIn("gate6_wired_target_casing", res["failing_gates"])

    def test_gate7_temp_viscosity_sensitivity_failures(self) -> None:
        # 1. Viscosity inversion (nu_40 <= nu_80)
        p_inv = make_passing_payload()
        p_inv["gate7_temp_viscosity_sensitivity"]["run_40c"]["realized_nu_m2_s"] = 1.0e-5
        res = v125.evaluate_m1_125(p_inv)
        self.assertEqual(res["verdict"], "fail_m1_125")
        self.assertIn("gate7_temp_viscosity_sensitivity", res["failing_gates"])

        # 2. Curve mismatch (> 0.1% from Walther)
        p_mis = make_passing_payload()
        p_mis["gate7_temp_viscosity_sensitivity"]["run_80c"]["realized_nu_m2_s"] *= 1.01
        res = v125.evaluate_m1_125(p_mis)
        self.assertEqual(res["verdict"], "fail_m1_125")
        self.assertIn("gate7_temp_viscosity_sensitivity", res["failing_gates"])

        # 3. Inverted physical sensitivity (80C drag higher than 40C drag)
        p_phys = make_passing_payload()
        p_phys["gate7_temp_viscosity_sensitivity"]["run_80c"]["drag_torque_nm"] = 2.0
        res = v125.evaluate_m1_125(p_phys)
        self.assertEqual(res["verdict"], "fail_m1_125")
        self.assertIn("gate7_temp_viscosity_sensitivity", res["failing_gates"])

        # 4. NaN metric rejected loudly
        p_nan = make_passing_payload()
        p_nan["gate7_temp_viscosity_sensitivity"]["run_40c"]["drag_torque_nm"] = float("nan")
        res = v125.evaluate_m1_125(p_nan)
        self.assertEqual(res["verdict"], "fail_m1_125")
        self.assertIn("gate7_temp_viscosity_sensitivity", res["failing_gates"])

    def test_gate8_audit_m1_075_and_path_leak_failures(self) -> None:
        for mut in (
            lambda p: p["gate8_audit_visuals"].update(m1_075_non_proprietary_verified=False),
            lambda p: p["gate8_audit_visuals"].update(slices_40c=[]),
            lambda p: p["gate8_audit_visuals"].update(
                slices_80c=["/work/particlesimulation-m1-125-offline-prep/slices.png"]
            ),
            lambda p: p["gate8_audit_visuals"].update(raw_sha256_manifest=[]),
        ):
            payload = make_passing_payload()
            mut(payload)
            res = v125.evaluate_m1_125(payload)
            self.assertEqual(res["verdict"], "fail_m1_125")
            self.assertIn("gate8_audit_visuals", res["failing_gates"])

    def test_evaluate_cli_sha256_manifest_and_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            raw_dir = tmp_path / "raw"
            raw_dir.mkdir()
            # One small file (<= 100 kB, ignored) and one large file (> 100 kB, hashed)
            (raw_dir / "small.txt").write_bytes(b"x" * 1024)
            big_bytes = b"M1-125-RAW-DATA" * 10000
            big_file = raw_dir / "casing_40c_state.bin"
            big_file.write_bytes(big_bytes)
            expected_sha = hashlib.sha256(big_bytes).hexdigest()

            payload = make_passing_payload()
            payload["gate8_audit_visuals"]["raw_sha256_manifest"] = []
            in_path = tmp_path / "input.json"
            in_path.write_text(json.dumps(payload), encoding="utf-8")

            out1 = tmp_path / "out1"
            out2 = tmp_path / "out2"
            for out_dir in (out1, out2):
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        str(HERE / "verify_m1_125.py"),
                        "--evaluate",
                        "--input",
                        str(in_path),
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
            self.assertEqual(parsed["verdict"], "pass_m1_125")
            self.assertEqual(len(parsed["raw_sha256_manifest"]), 1)
            self.assertEqual(parsed["raw_sha256_manifest"][0]["relative_path"], "casing_40c_state.bin")
            self.assertEqual(parsed["raw_sha256_manifest"][0]["sha256"], expected_sha)

            # Failing CLI exits 1
            fail_payload = copy.deepcopy(payload)
            fail_payload["gate1_host_lint"]["warnings"] = 2
            fail_in = tmp_path / "fail.json"
            fail_in.write_text(json.dumps(fail_payload), encoding="utf-8")
            proc_fail = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(HERE / "verify_m1_125.py"),
                    "--evaluate",
                    "--input",
                    str(fail_in),
                    "--raw-dir",
                    str(raw_dir),
                    "--out-dir",
                    str(tmp_path / "out_fail"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)


if __name__ == "__main__":
    unittest.main()
