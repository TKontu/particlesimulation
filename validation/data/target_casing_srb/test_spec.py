#!/usr/bin/env python3
"""Stdlib-only self-check suite for M1-113 (validation/data/target_casing_srb/).
Verifies CASING.png integrity, baseline_params.csv schema & derived consistency,
SRB geometry & pure-rolling kinematic identities, clearance bounds, WallMap
memory monotonicity, and estimate.py CLI execution. LLM-built.

Run: python3 -I validation/data/target_casing_srb/test_spec.py
"""
from __future__ import annotations

import csv
import hashlib
import math
import pathlib
import struct
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))

import estimate  # noqa: E402

CASING_PNG = REPO_ROOT / "docs/reference/CASING.png"
EXPECTED_PNG_BYTES = 81_163
EXPECTED_PNG_SHA256 = "3900b410e3228bd844ff892e47e191d77d9d64d37857af24274ea24b04465b1c"
REQUIRED_CSV_COLUMNS = [
    "symbol",
    "parameter",
    "value",
    "unit",
    "category",
    "status",
    "source_basis",
    "notes",
]
ALLOWED_STATUSES = {"missing_from_drawing", "derived", "repo_measured", "estimated"}


class TestTargetCasingSrbSpec(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.params = estimate.load_baseline_params()

    def test_casing_png_integrity(self) -> None:
        self.assertTrue(CASING_PNG.is_file(), f"Missing {CASING_PNG}")
        raw = CASING_PNG.read_bytes()
        self.assertEqual(len(raw), EXPECTED_PNG_BYTES)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_PNG_SHA256)
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        w, h = struct.unpack(">II", raw[16:24])
        self.assertEqual((w, h), (1920, 1080))

    def test_csv_schema_and_flags(self) -> None:
        with estimate.PARAMS_CSV.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            self.assertEqual(reader.fieldnames, REQUIRED_CSV_COLUMNS)
            rows = list(reader)

        self.assertGreaterEqual(len(rows), 30)
        symbols: set[str] = set()
        missing_count = 0
        for row in rows:
            sym = row["symbol"].strip()
            self.assertTrue(sym)
            self.assertNotIn(sym, symbols, f"Duplicate symbol {sym}")
            symbols.add(sym)
            val = float(row["value"])
            self.assertTrue(math.isfinite(val) and val > 0.0, f"Non-positive value for {sym}: {val}")
            self.assertIn(row["status"], ALLOWED_STATUSES)
            self.assertTrue(row["source_basis"].strip())
            if row["status"] == "missing_from_drawing":
                missing_count += 1
        self.assertGreaterEqual(missing_count, 20)

    def test_csv_derived_srb_consistency(self) -> None:
        g = estimate.srb_geometry(self.params)
        pairs = [
            ("D_p", g["D_p_mm"]),
            ("r_i", g["r_i_mm"]),
            ("r_o", g["r_o_mm"]),
            ("R_s", g["R_s_mm"]),
            ("z_c", g["z_c_mm"]),
            ("g_rr", g["gap_rr_chord_mm"]),
        ]
        for sym, calc in pairs:
            self.assertAlmostEqual(self.params[sym], calc, places=2, msg=f"Derived mismatch for {sym}")

    def test_srb_geometry_bounds(self) -> None:
        p = self.params
        g = estimate.srb_geometry(p)
        self.assertLess(p["d_b"], 2.0 * g["r_i_mm"])
        self.assertLess(2.0 * g["r_i_mm"], g["D_p_mm"])
        self.assertLess(g["D_p_mm"], 2.0 * g["r_o_mm"])
        self.assertLess(2.0 * g["r_o_mm"], 2.0 * g["R_s_mm"])
        self.assertLess(2.0 * g["R_s_mm"], p["D_b"])
        self.assertGreater(g["t_inner_min_mm"], 5.0)
        self.assertGreater(g["t_outer_min_mm"], 5.0)
        self.assertGreater(g["central_axial_gap_mm"], 2.0)
        self.assertGreater(g["outboard_axial_margin_mm"], 1.0)
        self.assertGreater(g["gap_rr_chord_mm"], p["t_cage"])
        self.assertGreater(g["gap_cage_side_mm"], 0.0)
        self.assertLess(g["D_w_end_mm"], p["D_w"])
        self.assertEqual(g["total_rollers_both_bearings"], 72.0)
        # Verify 72 rollers + rings + shaft + gear exceeds current MAX_BODIES = 64
        self.assertGreater(g["total_rollers_both_bearings"] + 6, 64)

    def test_srb_kinematic_identities(self) -> None:
        for rpm in (500.0, 1000.0, 3000.0, -1500.0):
            omega_i = 2.0 * math.pi * rpm / 60.0
            k = estimate.srb_kinematics(self.params, omega_i)
            # Pure rolling at outer (stationary) and inner (rotating) raceways
            self.assertAlmostEqual(k["v_outer_contact_m_s"], 0.0, places=12)
            self.assertAlmostEqual(k["v_inner_contact_m_s"], k["v_inner_ring_m_s"], places=12)
            # Cage ratio strictly in (0.35, 0.50)
            self.assertGreater(k["cage_to_shaft_ratio"], 0.35)
            self.assertLess(k["cage_to_shaft_ratio"], 0.50)
            # Relative roller spin opposes shaft rotation
            self.assertLess(k["omega_r_rel_rad_s"] * omega_i, 0.0)

    def test_fluid_volume_and_non_flooding_drain(self) -> None:
        fl = estimate.casing_fluid_and_drain(self.params)
        self.assertGreater(fl["v_sump_net_L"], 0.0)
        self.assertLess(fl["v_sump_net_L"], fl["v_sump_gross_L"])
        self.assertGreater(fl["v_total_L"], fl["v_sump_net_L"])
        self.assertGreater(fl["q_out_init_L_min"], fl["q_in_total_L_min"])
        self.assertLess(fl["h_head_eq_mm"], self.params["h_oil_max"])

    def test_wall_map_memory_and_caps(self) -> None:
        p = self.params
        casing_ext = (p["W_x_int"] * 1e-3, p["H_y_int"] * 1e-3, p["L_z_int"] * 1e-3)
        area = 2.0 * (casing_ext[0] * casing_ext[1] + casing_ext[1] * casing_ext[2] + casing_ext[0] * casing_ext[2]) * 1.35

        _, n20, gb20 = estimate.wall_map_dense_nodes(casing_ext, 2.0e-3)
        _, n15, gb15 = estimate.wall_map_dense_nodes(casing_ext, 1.5e-3)
        _, n10, gb10 = estimate.wall_map_dense_nodes(casing_ext, 1.0e-3)
        _, n05, gb05 = estimate.wall_map_dense_nodes(casing_ext, 0.5e-3)

        self.assertGreater(n20, estimate.MAX_MAP_NODES_1G)
        self.assertLess(n20, estimate.MAX_MAP_NODES_4G)
        self.assertGreater(n15, estimate.MAX_MAP_NODES_4G)
        self.assertGreater(gb10, estimate.RTX3090_USABLE_GB)
        self.assertLess(gb20, gb15)
        self.assertLess(gb15, gb10)
        self.assertLess(gb10, gb05)

        for dp, dense_gb in ((2.0e-3, gb20), (1.5e-3, gb15), (1.0e-3, gb10), (0.5e-3, gb05)):
            sparse_gb = estimate.wall_map_sparse_gb(area, dp)
            self.assertGreater(sparse_gb, 0.0)
            self.assertLess(sparse_gb, dense_gb)

    def test_measured_rates_and_cfl(self) -> None:
        r_lo, r_hi = estimate.load_measured_rates()
        self.assertGreater(r_lo, 2.0e6)
        self.assertLess(r_lo, r_hi)
        self.assertLess(r_hi, 5.0e6)

        c0, dt, lim = estimate.solver_dt(2.0e-3, 17.28, 0.090, 95e-6)
        self.assertAlmostEqual(c0, 172.8, places=6)
        self.assertEqual(lim, "acoustic")
        self.assertGreater(dt, 1e-6)
        self.assertLess(dt, 1e-5)

    def test_estimate_cli_runs_cleanly(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(HERE / "estimate.py")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("Feature clearance resolution", proc.stdout)
        self.assertIn("WallMap memory & GPU VRAM fit", proc.stdout)
        self.assertIn("Wall-time estimate", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
