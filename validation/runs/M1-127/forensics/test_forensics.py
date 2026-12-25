#!/usr/bin/env python3
"""Unit tests for M1-127 offline physics forensics (determinism, SHA-256, schema, CPU reconciliation)."""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
M127_DIR = HERE.parent
ANALYSE = HERE / "analyse.py"
SUMMARY = HERE / "summary.json"
PNG = HERE / "slices_diagnosis.png"
NOTES = HERE / "NOTES.md"
DESIGN_PLAN = M127_DIR / "DESIGN_PLAN.md"
RULES = M127_DIR / "RULES.md"
RUNPLAN = M127_DIR / "RUNPLAN.md"
DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs")


class TestM1127Forensics(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not SUMMARY.exists():
            subprocess.run([sys.executable, str(ANALYSE)], check=True)
        cls.data = json.loads(SUMMARY.read_text(encoding="utf-8"))

    def test_file_size_limits_and_no_abs_worktree_paths(self) -> None:
        text_files = (ANALYSE, SUMMARY, NOTES, DESIGN_PLAN, RULES, RUNPLAN, pathlib.Path(__file__))
        for p in text_files:
            self.assertTrue(p.exists(), f"Missing {p.name}")
            self.assertLess(p.stat().st_size, 100_000, f"{p.name} exceeds 100 kB")
        self.assertTrue(PNG.exists(), "Missing slices_diagnosis.png")
        self.assertLessEqual(PNG.stat().st_size, 400_000, "slices_diagnosis.png exceeds 400 kB")

        for p in (SUMMARY, NOTES, DESIGN_PLAN, RULES, RUNPLAN):
            txt = p.read_text(encoding="utf-8")
            self.assertNotIn("/work/particlesimulation-m1-127", txt, f"Absolute worktree path found in {p.name}")

    def test_schema_completeness(self) -> None:
        for key in (
            "schema_version",
            "provenance",
            "raw_input_sha256",
            "liu_reference",
            "literature_comparison",
            "track1_time_series",
            "track2_spatial_evacuation",
            "track3_torque_decomposition",
            "track4_m1035_boundary_layer",
        ):
            self.assertIn(key, self.data)

        t1 = self.data["track1_time_series"]
        for req in ("op10_2mm", "op10_15mm", "op10_1mm", "op11_2mm", "op11_15mm", "op11_1mm", "op12_2mm", "op12_15mm", "op12_1mm", "op11_1mm_monaghan_central", "op11_15mm_no_suction"):
            self.assertIn(req, t1)

        t3 = self.data["track3_torque_decomposition"]
        for req in ("op10_1mm_t0500ms", "op11_1mm_t0100ms", "op11_1mm_t0500ms", "op11_1mm_monaghan_central_t0500ms", "op12_1mm_t0500ms", "op11_1mm_steady_3snap_mean", "op12_1mm_steady_3snap_mean"):
            self.assertIn(req, t3)

        t4 = self.data["track4_m1035_boundary_layer"]
        for req in ("base_2mm", "base_1.5mm", "base_1mm"):
            self.assertIn(req, t4)
            self.assertIsNotNone(t4[req]["collector_flow_ml_s"])

    def test_raw_input_sha256_spot_checks(self) -> None:
        hashes = self.data["raw_input_sha256"]
        self.assertGreaterEqual(len(hashes), 6)
        for rel, expected in hashes.items():
            p = DATA_ROOT / rel
            self.assertTrue(p.exists(), f"Archived input missing: {rel}")
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(h, expected, f"SHA-256 mismatch for {rel}")

    def test_cpu_vs_recorded_torque_reconciliation(self) -> None:
        t3 = self.data["track3_torque_decomposition"]
        for tag in ("op11_1mm_t0050ms", "op11_1mm_t0100ms", "op11_1mm_t0500ms", "op11_1mm_monaghan_central_t0500ms", "op12_15mm_t0500ms", "op12_1mm_t0500ms"):
            xc = t3[tag]["crosscheck_vs_record"]
            self.assertLess(abs(xc["wheel"]["rel_err_pct"]), 5.0, f"{tag} wheel CPU error too high: {xc['wheel']}")
            self.assertLess(abs(xc["pinion"]["rel_err_pct"]), 10.0, f"{tag} pinion CPU error too high: {xc['pinion']}")

    def test_deterministic_json_reproduction(self) -> None:
        before = SUMMARY.read_bytes()
        subprocess.run([sys.executable, str(ANALYSE), "--no-plot"], check=True)
        after = SUMMARY.read_bytes()
        self.assertEqual(before, after, "Consecutive analyse.py runs did not produce byte-identical summary.json")


if __name__ == "__main__":
    unittest.main()
