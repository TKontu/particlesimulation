#!/usr/bin/env python3
"""Offline unit tests for M1-126 verification harness (R26/A138, 100% stdlib, zero GPU).

Authorship: LLM-built (R26/A138), not expert-reviewed.
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import math
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import verify_m1_126 as v  # noqa: E402


def _passing_gate_inputs() -> dict:
    return {
        "gate_1_hygiene": {
            "cargo_test_pass": True,
            "cargo_deny_pass": True,
            "compiler_warnings": 0,
            "clippy_warnings": 0,
        },
        "gate_2_stl_intake": {
            "binary_stl_watertight": True,
            "ascii_stl_watertight": True,
            "unit_normalization_ok": True,
            "rel_volume_err": 1.0e-12,
            "rejects_open_edge": True,
            "rejects_non_manifold": True,
            "rejects_degenerate": True,
            "rejects_inverted_normals": True,
            "rejects_non_finite": True,
            "rejects_invalid_unit": True,
        },
        "gate_3_provenance": {
            "schema_version": "1.0",
            "git_sha": "de2ef8efb72b4a07e6c4226f549405b58e4139f9",
            "git_dirty": False,
            "case_sha256": "a" * 64,
            "input_stl_hashes_present": True,
            "precision_boundaries_present": True,
            "hardware_telemetry_present": True,
            "determinism_metadata_present": True,
            "output_hashes_present": True,
            "audit_mismatches": 0,
            "audit_path_leaks": 0,
            "tamper_detected": True,
        },
        "gate_4_paraview_export": {
            "vtu_valid_xml": True,
            "vtp_valid_xml": True,
            "pvd_valid_xml": True,
            "n_vtu": 4096,
            "n_state": 4096,
            "precision_encoding": "Float64",
            "max_field_bound_rel_err": 0.0,
            "units": "SI",
            "pvd_paths_relative": True,
        },
        "gate_5_report_and_docs": {
            "report_rendered": True,
            "report_has_metrics_table": True,
            "report_has_ledger_table": True,
            "report_has_2d_slices": True,
            "report_has_provenance_block": True,
            "workflow_doc_exists": True,
            "readme_links_workflow_doc": True,
        },
        "gate_6_gpu_smoke": {
            "acceptance_pass": True,
            "ledger_closes_every_step": True,
            "housing_inside": 0,
            "peak_vram_mib": 342.5,
            "gpu_claim_a2000": True,
        },
        "gate_7_repeatability": {
            "case_hash_identical": True,
            "input_stl_hash_identical": True,
            "vtk_particle_counts_identical": True,
            "provenance_structure_identical": True,
        },
        "gate_8_auditability": {
            "m1_075_non_proprietary_verified": True,
            "summary_md_path": "validation/runs/M1-126/SUMMARY.md",
            "slice_figures": ["validation/runs/M1-126/slices_smoke_xy.png"],
            "worktree_path_leaks": 0,
        },
    }


class TestM1126OfflineHarness(unittest.TestCase):
    def test_preflight_matches_committed_json_byte_for_byte(self) -> None:
        committed = HERE / "workflow_preflight.json"
        self.assertTrue(committed.is_file(), "workflow_preflight.json must exist")
        with tempfile.TemporaryDirectory() as td:
            out_path = pathlib.Path(td) / "preflight.json"
            rc = v.main(["--preflight", "--out", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertEqual(out_path.read_bytes(), committed.read_bytes())
            text = committed.read_text(encoding="utf-8")
            self.assertLess(len(text.encode("utf-8")), 100 * 1024)
            self.assertNotIn("/work/", text)
            self.assertNotIn("worktree", text.lower())
            self.assertNotIn("/tmp/", text)

    def test_stl_binary_and_ascii_watertight_and_units(self) -> None:
        tris = v.make_box_triangles(120.0, 100.0, 60.0)
        bin_data = v.write_binary_stl_bytes(tris)
        asc_data = v.write_ascii_stl_bytes(tris)

        d_bin = v.validate_stl_mesh(bin_data, units="mm")
        d_asc = v.validate_stl_mesh(asc_data, units="mm")
        expected_vol = 0.12 * 0.10 * 0.06
        self.assertEqual(d_bin["format"], "binary")
        self.assertEqual(d_asc["format"], "ascii")
        self.assertTrue(d_bin["watertight"] and d_asc["watertight"])
        self.assertAlmostEqual(d_bin["signed_volume_m3"], expected_vol, places=12)
        self.assertAlmostEqual(d_asc["signed_volume_m3"], expected_vol, places=12)
        self.assertEqual(d_bin["open_edges"], 0)
        self.assertEqual(d_bin["non_manifold_edges"], 0)
        self.assertEqual(d_bin["orientation_mismatches"], 0)

        # Inch unit conversion check
        d_in = v.validate_stl_mesh(v.write_binary_stl_bytes(v.make_box_triangles(1.0, 2.0, 3.0)), units="in")
        self.assertAlmostEqual(d_in["volume_m3"], 6.0 * (0.0254 ** 3), places=12)

    def test_stl_loud_rejections(self) -> None:
        tris = v.make_box_triangles(10.0, 10.0, 10.0)
        # Missing 1 face -> open edges
        with self.assertRaises(ValueError):
            v.validate_stl_mesh(v.write_binary_stl_bytes(tris[:-1]), units="mm")
        # Inverted normals -> rejected unless fix_winding=True
        inv = v.write_binary_stl_bytes([(a, c, b) for a, b, c in tris])
        with self.assertRaises(ValueError):
            v.validate_stl_mesh(inv, units="mm")
        fixed = v.validate_stl_mesh(inv, units="mm", fix_winding=True)
        self.assertTrue(fixed["winding_fixed"])
        self.assertGreater(fixed["signed_volume_m3"], 0.0)
        # Degenerate zero-area triangle
        degen = list(tris) + [((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0))]
        with self.assertRaises(ValueError):
            v.validate_stl_mesh(v.write_binary_stl_bytes(degen), units="mm")
        # Non-finite vertex
        bad_nan = list(tris)
        bad_nan[0] = ((math.nan, 0.0, 0.0), bad_nan[0][1], bad_nan[0][2])
        with self.assertRaises(ValueError):
            v.validate_stl_mesh(v.write_binary_stl_bytes(bad_nan), units="mm")
        # Unknown or missing unit
        with self.assertRaises(ValueError):
            v.validate_stl_mesh(v.write_binary_stl_bytes(tris), units="ft")
        with self.assertRaises(ValueError):
            v.validate_stl_mesh(v.write_binary_stl_bytes(tris), units=None)

    def test_provenance_audit_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "inputs").mkdir()
            stl_bytes = v.write_binary_stl_bytes(v.make_box_triangles(10.0, 10.0, 10.0))
            (root / "inputs/h.stl").write_bytes(stl_bytes)
            (root / "record.json").write_text('{"ok":true}\n', encoding="utf-8")

            manifest = v.build_provenance_manifest(
                root_dir=root,
                git_sha="de2ef8efb72b4a07e6c4226f549405b58e4139f9",
                git_dirty=False,
                case_payload={"schema_version": "1.0", "spacing_m": 0.002},
                input_geometries=[{"role": "housing", "relative_path": "inputs/h.stl", "units_source": "mm"}],
                output_artifacts=[("record.json", "run_record")],
                active_options={"precision": "f32"},
                hardware={"device_name": "RTX A2000 12GB"},
                determinism={"deterministic_mode": True},
            )
            ok = v.audit_provenance_manifest(manifest, root, strict=True)
            self.assertTrue(ok["passed"])
            self.assertEqual(ok["checked_files"], 2)

            # 1-byte tamper
            (root / "record.json").write_text('{"ok":false}\n', encoding="utf-8")
            bad = v.audit_provenance_manifest(manifest, root, strict=False)
            self.assertFalse(bad["passed"])
            self.assertGreaterEqual(len(bad["mismatches"]), 1)
            with self.assertRaises(ValueError):
                v.audit_provenance_manifest(manifest, root, strict=True)

            # Path leak rejection
            leaky = copy.deepcopy(manifest)
            leaky["outputs"][0]["relative_path"] = "/work/particlesimulation/record.json"
            bad_leak = v.audit_provenance_manifest(leaky, root, strict=False)
            self.assertFalse(bad_leak["passed"])
            self.assertEqual(len(bad_leak["path_leaks"]), 1)

    def test_vtk_vtu_vtp_pvd_round_trip_and_fp32_precision(self) -> None:
        particles = v._make_synthetic_particles(3, 3, 3)  # 27 particles
        vtu64 = v.export_particles_vtu(
            particles, time_s=0.2, git_sha="0" * 40, case_sha256="1" * 64, precision_encoding="Float64"
        )
        p64 = v.parse_particles_vtu(vtu64)
        self.assertEqual(p64["n_points"], 27)
        self.assertEqual(p64["field_data"]["units"], "SI")
        self.assertEqual(p64["field_data"]["precision_encoding"], "Float64")
        self.assertAlmostEqual(p64["bounds"]["pressure_pa"][1], max(p["pressure"] for p in particles), places=12)

        vtu32 = v.export_particles_vtu(
            particles, time_s=0.2, git_sha="0" * 40, case_sha256="1" * 64, precision_encoding="Float32"
        )
        p32 = v.parse_particles_vtu(vtu32)
        self.assertEqual(p32["n_points"], 27)
        self.assertEqual(p32["field_data"]["precision_encoding"], "Float32")
        self.assertLess(
            abs(p32["bounds"]["pressure_pa"][1] - max(p["pressure"] for p in particles)) / max(p["pressure"] for p in particles),
            1e-6,
        )

        vtp = v.export_rigid_body_vtp(
            v.make_box_triangles(0.1, 0.1, 0.1), body_label="rotor", time_s=0.2, omega_rad_s=5.0, angle_rad=0.5
        )
        pvtp = v.parse_rigid_body_vtp(vtp)
        self.assertEqual(pvtp["n_polys"], 12)
        self.assertEqual(pvtp["field_data"]["body_label"], "rotor")

        pvd = v.export_pvd_collection([{"timestep": 0.2, "part": 0, "file": "paraview/p_0001.vtu"}])
        ppvd = v.parse_pvd_collection(pvd)
        self.assertEqual(len(ppvd), 1)
        self.assertEqual(ppvd[0]["file"], "paraview/p_0001.vtu")
        with self.assertRaises(ValueError):
            v.export_pvd_collection([{"timestep": 0.2, "part": 0, "file": "/work/abs.vtu"}])

    def test_dry_run_lists_all_8_gates(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = v.main(["--dry-run"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        for idx in range(1, 9):
            self.assertIn(f"Gate {idx} ", out)

    def test_evaluate_pass_and_raw_manifest_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp = root / "inputs.json"
            inp.write_text(json.dumps(_passing_gate_inputs()), encoding="utf-8")
            raw_dir = root / "raw"
            raw_dir.mkdir()
            (raw_dir / "small.txt").write_bytes(b"x" * 1024)
            (raw_dir / "big_state.bin").write_bytes(b"A" * (120 * 1024))
            out_dir = root / "out"

            rc = v.main(["--evaluate", "--input", str(inp), "--out-dir", str(out_dir), "--raw-dir", str(raw_dir)])
            self.assertEqual(rc, 0)
            res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["verdict"], "pass_m1_126")
            self.assertTrue(res["passed"])
            self.assertEqual(len(res["raw_output_manifest_sha256"]), 1)
            self.assertEqual(res["raw_output_manifest_sha256"][0]["relative_path"], "big_state.bin")
            self.assertEqual(
                res["raw_output_manifest_sha256"][0]["sha256"],
                v.sha256_bytes(b"A" * (120 * 1024)),
            )

    def test_evaluate_each_gate_failure_branch(self) -> None:
        mutations = [
            ("gate_1", lambda d: d["gate_1_hygiene"].update({"compiler_warnings": 1})),
            ("gate_2", lambda d: d["gate_2_stl_intake"].update({"rejects_open_edge": False})),
            ("gate_3", lambda d: d["gate_3_provenance"].update({"git_dirty": True})),
            ("gate_4", lambda d: d["gate_4_paraview_export"].update({"n_vtu": 4095})),
            ("gate_5", lambda d: d["gate_5_report_and_docs"].update({"readme_links_workflow_doc": False})),
            ("gate_6", lambda d: d["gate_6_gpu_smoke"].update({"peak_vram_mib": 13000.0})),
            ("gate_7", lambda d: d["gate_7_repeatability"].update({"case_hash_identical": False})),
            ("gate_8", lambda d: d["gate_8_auditability"].update({"summary_md_path": "/work/leak/SUMMARY.md"})),
            ("gate_6", lambda d: d["gate_6_gpu_smoke"].update({"peak_vram_mib": float("nan")})),
        ]
        for expected_gate, mutate in mutations:
            d = _passing_gate_inputs()
            mutate(d)
            res = v.evaluate_gates(d, [])
            self.assertFalse(res["passed"], f"expected fail for {expected_gate}")
            self.assertEqual(res["verdict"], "fail_m1_126")
            failed_ids = [g["gate_id"] for g in res["gates"] if not g["passed"]]
            self.assertIn(expected_gate, failed_ids)


if __name__ == "__main__":
    unittest.main()
