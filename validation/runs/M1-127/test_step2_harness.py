#!/usr/bin/env python3
"""Offline CPU unit tests for M1-127 Step 2 case builder and verdict harness.

LLM-built (R26/A143), not expert-reviewed. Pure offline CPU (unittest).
Zero GPU usage; zero Rust compilation.
"""
from __future__ import annotations

import importlib.util
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
BUILD_CASES_PATH = HERE / "build_cases.py"
ANALYSE_WAVES_PATH = HERE / "analyse_waves.py"


def _load(name: str, path: pathlib.Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bc = _load("m1_127_build_cases", BUILD_CASES_PATH)
aw = _load("m1_127_analyse_waves", ANALYSE_WAVES_PATH)


def _write_synthetic_psstate(path: pathlib.Path, fluid: np.ndarray, time_s: float = 0.40) -> None:
    """Write a minimal valid PSSTATE format-2 binary with N fluid particles [x,y,z,vx,vy,vz,rho]."""
    n = len(fluid)
    header = {"time_s": time_s, "host_arrays": 0, "particles": n}
    hdr_bytes = json.dumps(header, sort_keys=True).encode("utf-8")
    parts = [b"PSSTATE\0", struct.pack("<IQ", 2, len(hdr_bytes)), hdr_bytes]
    for col in range(7):
        arr = np.ascontiguousarray(fluid[:, col], dtype="<f8")
        parts.append(struct.pack("<IQ", 8, n))
        parts.append(arr.tobytes())
    removed = np.zeros(n, dtype="<u4")
    parts.append(struct.pack("<IQ", 4, n))
    parts.append(removed.tobytes())
    parts.append(b"\0" * 8)  # trailing footer
    path.write_bytes(b"".join(parts))


def _make_healthy_fzg_record(
    case_obj: dict[str, Any],
    *,
    t1_nm: float = 0.03,
    t2_nm: float = 0.30,
    n_samples: int = 20,
    t_window: tuple[float, float] = (0.15, 0.35),
    vram_mib: float = 1200.0,
    n_fluid: int = 100_000,
    guard_ever_put_back: int = 100,
    guard_imp_ns: float = 0.001,
) -> dict[str, Any]:
    scene_cfg = case_obj["scene"]
    ts = np.linspace(t_window[0], t_window[1], n_samples)
    bodies_bl = []
    for b in scene_cfg["bodies"]:
        lbl = b["label"]
        tq = t1_nm if lbl == "pinion" else t2_nm
        bodies_bl.append({"label": lbl, "series": [[float(t), 0.0, float(tq)] for t in ts]})
    return {
        "case": scene_cfg,
        "scene": {
            "end_time_s": float(scene_cfg["wcsph"]["end_time_s"]),
            "initial_state": {"fluid_particles": n_fluid},
            "acceptance": {"pass": True, "finite": True, "fluid_deeper_than_spacing_inside_bodies": 0},
            "fluid_inside_housing_walls_end": {"inside": 0},
            "performance": {"peak_device_memory_mib": vram_mib},
            "wall_map_guard": {
                "liquid_particles_ever_put_back": guard_ever_put_back,
                "totals": [{"group": 1, "uses": 10, "impulse_n_s": [guard_imp_ns, 0.0, 0.0]}],
            },
            "body_loads": {"bodies": bodies_bl},
        },
    }


class TestBuildCases(unittest.TestCase):
    def test_diag_shear_bl_spacings_and_clearances(self) -> None:
        for dp_mm in (2.0, 1.5, 1.0):
            obj = bc.build_diag_shear_bl(dp_mm=dp_mm)
            sc = obj["scene"]
            self.assertAlmostEqual(sc["spacing_m"], dp_mm * 1e-3, places=9)
            self.assertEqual(sc["density_kg_m3"], 885.0)
            self.assertEqual(sc["sound_speed_m_s"], 100.0)
            self.assertAlmostEqual(sc["wcsph"]["viscosity_pa_s"], 0.103545, places=9)
            self.assertEqual(sc["wcsph"]["end_time_s"], 0.40)
            cyl = sc["bodies"][0]["shape"]["cylinder"]
            self.assertEqual(cyl["radius_m"], 0.075)
            self.assertEqual(cyl["length_m"], 0.010)
            support = 3.0 * sc["spacing_m"]
            lx, ly, lz = sc["housing"]["size_m"]
            cx, cy, cz = cyl["centre_m"]
            self.assertGreaterEqual(cx - cyl["radius_m"], support)
            self.assertGreaterEqual(lx - (cx + cyl["radius_m"]), support)
            self.assertGreaterEqual(cy - cyl["radius_m"], support)
            self.assertGreaterEqual(ly - (cy + cyl["radius_m"]), support)
            self.assertGreaterEqual(cz - 0.5 * cyl["length_m"], support)
            self.assertGreaterEqual(lz - (cz + 0.5 * cyl["length_m"]), support)

    def test_diag_wheel_only_standard_and_narrow_0p5mm(self) -> None:
        std = bc.build_diag_wheel_only(op_id="OP-11", dp_mm=1.5)
        self.assertEqual(std["scene"]["housing"]["size_m"], [0.150, 0.171, 0.056])
        self.assertEqual(len(std["scene"]["bodies"]), 1)
        self.assertEqual(std["scene"]["bodies"][0]["label"], "wheel")
        self.assertEqual(std["scene"]["bodies"][0]["shape"]["involute_gear"]["teeth"], 24)
        self.assertAlmostEqual(std["scene"]["fill_height_m"], 0.0533, places=6)

        narrow = bc.build_diag_wheel_only(op_id="OP-12", dp_mm=0.5, narrow_0p5mm=True)
        self.assertEqual(narrow["scene"]["housing"]["size_m"], [0.150, 0.171, 0.024])
        self.assertAlmostEqual(narrow["scene"]["spacing_m"], 0.0005, places=9)
        self.assertAlmostEqual(narrow["scene"]["bodies"][0]["shape"]["involute_gear"]["centre_m"][2], 0.012, places=6)

        # Narrow 24 mm housing at 2.0 mm has 5.0 mm z-clearance < 6.0 mm support -> rejected
        with self.assertRaises(ValueError):
            bc.build_diag_wheel_only(op_id="OP-11", dp_mm=2.0, narrow_0p5mm=True)

    def test_diag_fzg_2mm_pair_baseline_and_compact(self) -> None:
        for op_id in ("OP-10", "OP-11", "OP-12"):
            for dp_mm in (2.0, 1.5):
                base = bc.build_diag_fzg_2mm_pair(op_id=op_id, dp_mm=dp_mm, housing="baseline")
                comp = bc.build_diag_fzg_2mm_pair(op_id=op_id, dp_mm=dp_mm, housing="compact")
                self.assertEqual(base["scene"]["housing"]["size_m"], [0.260, 0.171, 0.056])
                self.assertEqual(comp["scene"]["housing"]["size_m"], [0.210, 0.175, 0.056])
                # Exact center distance a = 91.5 mm and immersion z_oil_rel = 32.2 mm preserved
                p1 = comp["scene"]["bodies"][0]["shape"]["involute_gear"]
                p2 = comp["scene"]["bodies"][1]["shape"]["involute_gear"]
                self.assertAlmostEqual(p2["centre_m"][0] - p1["centre_m"][0], 0.0915, places=9)
                self.assertAlmostEqual(p1["centre_m"][1] - comp["scene"]["fill_height_m"], 0.0322, places=9)
                support = 3.0 * comp["scene"]["spacing_m"]
                self.assertGreaterEqual(p1["centre_m"][0] - 0.5 * p1["tip_diameter_m"], support)
                self.assertGreaterEqual(0.210 - (p2["centre_m"][0] + 0.5 * p2["tip_diameter_m"]), support)

    def test_diag_disk_film_short_and_with_overrides(self) -> None:
        obj = bc.build_diag_disk_film_short(
            dp_mm=1.0,
            wcsph_overrides=bc.parse_with_overrides(
                ["flag_bool=true", "flag_int=7", "flag_float=0.25", "flag_null=null", "flag_str=balsara"]
            ),
        )
        sc = obj["scene"]
        self.assertEqual(sc["spacing_m"], 0.001)
        self.assertEqual(sc["wcsph"]["end_time_s"], 0.80)
        self.assertEqual(sc["wcsph"]["reorder_every"], 1000)
        self.assertIs(sc["wcsph"]["flag_bool"], True)
        self.assertEqual(sc["wcsph"]["flag_int"], 7)
        self.assertEqual(sc["wcsph"]["flag_float"], 0.25)
        self.assertIsNone(sc["wcsph"]["flag_null"])
        self.assertEqual(sc["wcsph"]["flag_str"], "balsara")

    def test_invalid_inputs_rejected(self) -> None:
        with self.assertRaises(ValueError):
            bc.build_diag_shear_bl(dp_mm=3.0)
        with self.assertRaises(ValueError):
            bc.build_diag_wheel_only(op_id="OP-03", dp_mm=1.5)
        with self.assertRaises(ValueError):
            bc.build_diag_fzg_2mm_pair(op_id="OP-11", dp_mm=1.0)
        with self.assertRaises(ValueError):
            bc.build_diag_fzg_2mm_pair(op_id="OP-11", dp_mm=2.0, housing="invalid")
        with self.assertRaises(ValueError):
            bc.parse_with_overrides(["missing_equals"])

    def test_cli_determinism_and_no_absolute_paths(self) -> None:
        cmd = [sys.executable, "-I", str(BUILD_CASES_PATH), "--all-wave1", "--dry-run", "--manifest"]
        r1 = subprocess.run(cmd, check=True, capture_output=True, text=True)
        r2 = subprocess.run(cmd, check=True, capture_output=True, text=True)
        self.assertEqual(r1.stdout, r2.stdout)
        self.assertNotIn("/work/", r1.stdout)
        data = json.loads(r1.stdout)
        self.assertEqual(len(data["cases"]), 11)
        for entry in data["cases"]:
            self.assertEqual(len(entry["sha256"]), 64)


class TestMetricExtractors(unittest.TestCase):
    def test_diag_shear_bl_analytic_profile_and_psstate_roundtrip(self) -> None:
        case_obj = bc.build_diag_shear_bl(dp_mm=2.0)
        sc = case_obj["scene"]
        dp = sc["spacing_m"]
        cyl = sc["bodies"][0]["shape"]["cylinder"]
        cx, cy, cz = cyl["centre_m"]
        R = cyl["radius_m"]
        hl = 0.5 * cyl["length_m"]
        om = sc["bodies"][0]["omega_rad_s"]
        h_oil = sc["fill_height_m"]

        # Uniform 2.0 mm lattice on both sides of the disk with analytic u_theta/v_disk = exp(-d / 3.0 mm)
        xs = np.arange(0.5 * dp, sc["housing"]["size_m"][0], dp)
        ys = np.arange(0.5 * dp, h_oil, dp)
        zs = np.concatenate([
            np.arange(cz + hl + 0.5 * dp, cz + hl + 8.0e-3, dp),
            np.arange(cz - hl - 0.5 * dp, cz - hl - 8.0e-3, -dp),
        ])
        X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
        pts_x, pts_y, pts_z = X.ravel(), Y.ravel(), Z.ravel()
        dx, dy = pts_x - cx, pts_y - cy
        r = np.hypot(dx, dy)
        d_face = np.abs(pts_z - cz) - hl
        # Analytic exponential profile: integral_0^8 exp(-d/3) dd = 3*(1 - exp(-8/3)) = 2.7916 mm
        u_over_v = np.exp(-d_face / 0.003)
        u_th = u_over_v * om * r
        vx = -u_th * dy / np.maximum(r, 1e-12)
        vy = u_th * dx / np.maximum(r, 1e-12)
        vz = np.zeros_like(vx)
        rho = np.full_like(vx, sc["density_kg_m3"])
        fluid = np.column_stack([pts_x, pts_y, pts_z, vx, vy, vz, rho])

        with tempfile.TemporaryDirectory() as td:
            sp = pathlib.Path(td) / "test.state_0001.bin"
            _write_synthetic_psstate(sp, fluid, time_s=0.40)
            hdr, fl_read = aw.read_psstate(sp)
            self.assertAlmostEqual(hdr["time_s"], 0.40, places=6)
            np.testing.assert_allclose(fl_read, fluid)

        m = aw.extract_diag_shear_bl_metrics(fluid, case_obj)
        self.assertGreater(m["fill_0"], 0.90)
        self.assertLess(m["fill_0"], 1.10)
        # Discretized 2 mm bins at d = 1, 3, 5, 7 mm -> sum of 4 bins of width 1 mm (Wait: 1 mm bins with 2 mm lattice populate half the bins)
        self.assertGreater(m["delta_1_mm"], 1.0)
        self.assertIsNotNone(m["profile_by_dp"][1]["u_over_vdisk"])

        conv_ok = aw.compute_delta1_convergence({2.0: 3.4, 1.5: 3.6, 1.0: 3.5})
        self.assertTrue(conv_ok["converged_within_20pct"])
        conv_bad = aw.compute_delta1_convergence({2.0: 1.5, 1.5: 1.4, 1.0: 0.7})
        self.assertFalse(conv_bad["converged_within_20pct"])

    def test_diag_disk_film_short_collector_and_csv(self) -> None:
        case_obj = bc.build_diag_disk_film_short(dp_mm=1.0)
        dp_m = case_obj["scene"]["spacing_m"]
        vol_p = dp_m**3
        # Exact 80 mL/s rate -> 80,000 particles/s at 1.0 mm
        ts = np.linspace(0.0, 0.80, 17)
        counts = ts * 80_000.0
        rec = {
            "case": case_obj["scene"],
            "scene": {"circulation": {"particle_volume_m3": vol_p, "series": [[float(t), float(c)] for t, c in zip(ts, counts)]}},
        }
        m = aw.extract_diag_disk_film_short_metrics(rec, baseline_collector_ml_s=34.4)
        self.assertAlmostEqual(m["collector_q_ml_s"], 80.0, places=3)
        self.assertAlmostEqual(m["collector_improvement_pct"], (80.0 - 34.4) / 34.4 * 100.0, places=2)

        with tempfile.TemporaryDirectory() as td:
            csv_p = pathlib.Path(td) / "collector.csv"
            csv_p.write_text("t_s,collected_ml\n0.40,10.0\n0.60,26.0\n0.80,42.0\n", encoding="utf-8")
            m_csv = aw.extract_diag_disk_film_short_metrics(rec, collector_csv=csv_p, baseline_collector_ml_s=40.0)
            self.assertAlmostEqual(m_csv["collector_q_ml_s"], 80.0, places=3)
            self.assertAlmostEqual(m_csv["collector_improvement_pct"], 100.0, places=2)

    def test_fzg_metrics_and_9_of_9_health_gates(self) -> None:
        case_obj = bc.build_diag_fzg_2mm_pair(op_id="OP-11", dp_mm=2.0)
        rec = _make_healthy_fzg_record(case_obj, t1_nm=0.03, t2_nm=0.30)
        m = aw.extract_fzg_metrics(rec, op_id="OP-11")
        self.assertTrue(m["health"]["health_pass"])
        self.assertEqual(m["health"]["passed"], 9)
        self.assertEqual(m["health"]["total"], 9)
        om1 = abs(case_obj["scene"]["bodies"][0]["omega_rad_s"])
        om2 = abs(case_obj["scene"]["bodies"][1]["omega_rad_s"])
        self.assertAlmostEqual(m["P_1_w"], 0.03 * om1, places=3)
        self.assertAlmostEqual(m["P_2_w"], 0.30 * om2, places=3)
        self.assertAlmostEqual(m["f_1"], m["P_1_w"] / m["P_total_w"], places=4)

        # Break VRAM gate -> 8/9
        rec_vram = _make_healthy_fzg_record(case_obj, vram_mib=13000.0)
        m_vram = aw.extract_fzg_metrics(rec_vram, op_id="OP-11")
        self.assertFalse(m_vram["health"]["health_pass"])
        self.assertFalse(m_vram["health"]["checks"]["vram_le_12gib"])
        self.assertEqual(m_vram["health"]["passed"], 8)

        # Break steady_samples gate -> 8/9
        rec_samp = _make_healthy_fzg_record(case_obj, n_samples=5)
        m_samp = aw.extract_fzg_metrics(rec_samp, op_id="OP-11")
        self.assertFalse(m_samp["health"]["checks"]["steady_samples_ge_10"])


class TestRulesVerdicts(unittest.TestCase):
    def _clean_veto(self, *, is_combined: bool = False, speed: float = 0.230) -> dict[str, Any]:
        return aw.check_hard_veto(
            sm86_spill_bytes=0,
            mixed_2mm_gpu_h_per_s=speed,
            small_set_passed=39,
            small_set_new_fails=0,
            small_set_new_stops=0,
            health_gates_passed=9,
            health_gates_total=9,
            is_combined=is_combined,
        )

    def test_hard_veto_branches(self) -> None:
        self.assertTrue(self._clean_veto(is_combined=False, speed=0.240)["pass"])
        # 0.245 fails individual (<=0.240) but passes combined (<=0.250)
        self.assertFalse(self._clean_veto(is_combined=False, speed=0.245)["pass"])
        self.assertTrue(self._clean_veto(is_combined=True, speed=0.245)["pass"])
        self.assertFalse(self._clean_veto(is_combined=True, speed=0.251)["pass"])
        # Spill > 0
        v_spill = aw.check_hard_veto(sm86_spill_bytes=16, mixed_2mm_gpu_h_per_s=0.226, small_set_passed=39)
        self.assertTrue(v_spill["vetoed"])
        self.assertFalse(v_spill["checks"]["zero_sm86_spill"])
        # small_set < 39 or new fails/stops
        v_ss = aw.check_hard_veto(sm86_spill_bytes=0, mixed_2mm_gpu_h_per_s=0.226, small_set_passed=38, small_set_new_fails=1)
        self.assertTrue(v_ss["vetoed"])
        # health < 9/9
        v_h = aw.check_hard_veto(sm86_spill_bytes=0, mixed_2mm_gpu_h_per_s=0.226, small_set_passed=39, health_gates_passed=8)
        self.assertTrue(v_h["vetoed"])

    def test_judge_c1_and_winner_selection(self) -> None:
        veto = self._clean_veto(speed=0.231)
        c1a = aw.judge_c1(
            fill_0_1mm=0.78, delta1_max_dev_pct=12.0, disk_film_improvement_pct=90.0,
            hard_veto=veto, candidate_name="C1a_balsara", mixed_2mm_gpu_h_per_s=0.231,
        )
        c1b = aw.judge_c1(
            fill_0_1mm=0.82, delta1_max_dev_pct=10.0, disk_film_improvement_pct=95.0,
            hard_veto=veto, candidate_name="C1b_muscl", mixed_2mm_gpu_h_per_s=0.235,
        )
        self.assertTrue(c1a["keep"])
        self.assertTrue(c1b["keep"])
        sel = aw.select_c1_winner(c1a, c1b)
        self.assertEqual(sel["winner"], "C1b_muscl")

        c1_fail = aw.judge_c1(
            fill_0_1mm=0.45, delta1_max_dev_pct=25.0, disk_film_improvement_pct=20.0,
            hard_veto=veto, candidate_name="C1a_balsara",
        )
        self.assertFalse(c1_fail["keep"])
        self.assertEqual(aw.select_c1_winner(c1_fail, c1b)["winner"], "C1b_muscl")
        self.assertIsNone(aw.select_c1_winner(c1_fail, c1_fail)["winner"])

    def test_judge_c2_branches(self) -> None:
        veto = self._clean_veto(speed=0.227)
        ok = aw.judge_c2(
            p1_baseline_w=25.0, p1_candidate_w=14.0, f1_baseline=0.42, f1_candidate=0.25,
            dense_wheel_torque_baseline_nm=0.10, dense_wheel_torque_candidate_nm=0.092, hard_veto=veto,
        )
        self.assertTrue(ok["keep"])

        # Collapse dense wheel torque > 20% -> reject
        bad_dense = aw.judge_c2(
            p1_baseline_w=25.0, p1_candidate_w=14.0, f1_baseline=0.42, f1_candidate=0.25,
            dense_wheel_torque_baseline_nm=0.10, dense_wheel_torque_candidate_nm=0.075, hard_veto=veto,
        )
        self.assertFalse(bad_dense["keep"])
        self.assertTrue(any("collapsed" in r for r in bad_dense["reasons"]))

        # f_1 improves < 5 pp -> reject
        bad_f1 = aw.judge_c2(
            p1_baseline_w=25.0, p1_candidate_w=18.0, f1_baseline=0.42, f1_candidate=0.39,
            dense_wheel_torque_baseline_nm=0.10, dense_wheel_torque_candidate_nm=0.098, hard_veto=veto,
        )
        self.assertFalse(bad_f1["keep"])

    def test_judge_c3_branches(self) -> None:
        veto = self._clean_veto(speed=0.232)
        ok = aw.judge_c3(
            p2_op11_baseline_w=34.0, p2_op12_baseline_w=52.0,
            p2_op11_candidate_w=62.0, p2_op12_candidate_w=135.0,
            laminar_small_set_zero_ulp=True, hard_veto=veto,
        )
        self.assertTrue(ok["keep"])

        bad_ratio = aw.judge_c3(
            p2_op11_baseline_w=34.0, p2_op12_baseline_w=52.0,
            p2_op11_candidate_w=62.0, p2_op12_candidate_w=105.0,
            laminar_small_set_zero_ulp=True, hard_veto=veto,
        )
        self.assertFalse(bad_ratio["keep"])

        bad_ulp = aw.judge_c3(
            p2_op11_baseline_w=34.0, p2_op12_baseline_w=52.0,
            p2_op11_candidate_w=62.0, p2_op12_candidate_w=135.0,
            laminar_small_set_zero_ulp=False, hard_veto=veto,
        )
        self.assertFalse(bad_ulp["keep"])

    def test_judge_c5_branches(self) -> None:
        veto = self._clean_veto(is_combined=True, speed=0.244)
        skip = aw.judge_c5(
            c1_collector_ml_s=135.0, c5_collector_ml_s=None,
            f1_reference=None, f1_with_c5=None, hard_veto=None,
        )
        self.assertEqual(skip["verdict"], "skipped_not_needed")

        keep = aw.judge_c5(
            c1_collector_ml_s=90.0, c5_collector_ml_s=115.0,
            f1_reference=0.20, f1_with_c5=0.22, hard_veto=veto,
        )
        self.assertTrue(keep["keep"])

        bad_f1 = aw.judge_c5(
            c1_collector_ml_s=90.0, c5_collector_ml_s=120.0,
            f1_reference=0.20, f1_with_c5=0.26, hard_veto=veto,
        )
        self.assertFalse(bad_f1["keep"])

    def test_step3_advance_and_dead_end_rule(self) -> None:
        veto = self._clean_veto(is_combined=True, speed=0.242)
        adv = aw.judge_step3_advance(
            op10={"P_total_w": 26.0, "P_2_w": 20.0, "f_1": 0.23},
            op11={"P_total_w": 90.0, "P_2_w": 72.0, "f_1": 0.20},
            op12={"P_total_w": 195.0, "P_2_w": 162.0, "f_1": 0.17},
            hard_veto=veto,
        )
        self.assertTrue(adv["advance_to_step3"])

        hold = aw.judge_step3_advance(
            op10={"P_total_w": 26.0, "P_2_w": 20.0, "f_1": 0.23},
            op11={"P_total_w": 90.0, "P_2_w": 72.0, "f_1": 0.31},
            op12={"P_total_w": 120.0, "P_2_w": 90.0, "f_1": 0.25},
            hard_veto=veto,
        )
        self.assertFalse(hold["advance_to_step3"])

        de_trig = aw.check_dead_end_rule(
            gap_closure_pct=72.0, f1_op11=0.22, f1_op12=0.24, submerged_wheel_trough_fill=0.04
        )
        self.assertTrue(de_trig["triggered"])

        de_no = aw.check_dead_end_rule(
            gap_closure_pct=72.0, f1_op11=0.22, f1_op12=0.24, submerged_wheel_trough_fill=0.18
        )
        self.assertFalse(de_no["triggered"])

    def test_verdict_cli_determinism_and_no_absolute_paths(self) -> None:
        bundle = {
            "hard_veto": {
                "sm86_spill_bytes": 0,
                "mixed_2mm_gpu_h_per_s": 0.235,
                "small_set_passed": 39,
                "is_combined": True,
            },
            "dead_end": {
                "gap_closure_pct": 70.0,
                "f1_op11": 0.21,
                "f1_op12": 0.23,
                "submerged_wheel_trough_fill": 0.05,
            },
        }
        with tempfile.TemporaryDirectory() as td:
            in_p = pathlib.Path(td) / "bundle.json"
            in_p.write_text(json.dumps(bundle), encoding="utf-8")
            cmd = [sys.executable, "-I", str(ANALYSE_WAVES_PATH), "--mode", "verdict", "--in", str(in_p)]
            r1 = subprocess.run(cmd, check=True, capture_output=True, text=True)
            r2 = subprocess.run(cmd, check=True, capture_output=True, text=True)
            self.assertEqual(r1.stdout, r2.stdout)
            self.assertNotIn("/work/", r1.stdout)
            parsed = json.loads(r1.stdout)
            self.assertTrue(parsed["hard_veto"]["pass"])
            self.assertTrue(parsed["dead_end"]["triggered"])


if __name__ == "__main__":
    unittest.main()
