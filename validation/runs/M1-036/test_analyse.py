#!/usr/bin/env python3
"""Synthetic-fixture unit tests for validation/runs/M1-036/analyse.py (0 GPU).

LLM-built (R26/A116), not expert-reviewed.
Run: python3 validation/runs/M1-036/test_analyse.py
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

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


analyse = _load_module("m1036_analyse", HERE / "analyse.py")
build_case = _load_module("fzg_build_case", REPO_ROOT / "validation/data/fzg_cpt/build_case.py")


def make_synthetic_record(
    op_id: str = "OP-11",
    *,
    p_pinion_w: float = 15.0,
    p_wheel_w: float = 85.0,
    end_time_s: float = 0.5,
    acceptance_pass: bool = True,
    housing_inside: int = 0,
    vram_mib: float = 1450.0,
    guard_ever_put_back: int = 120,
    guard_impulse_ns: float = 0.002,
    n_fluid: int = 220000,
    runaway_count: int | None = None,
) -> dict:
    case = build_case.build_case(op_id, dp_mm=2.0, end_time_s=end_time_s, profile="cuda-floor-030")
    sc_case = case["scene"]
    w1 = float(sc_case["bodies"][0]["omega_rad_s"])
    w2 = float(sc_case["bodies"][1]["omega_rad_s"])
    # Fluid torque opposes rotation: T_1 < 0 for w1 > 0, T_2 > 0 for w2 < 0
    t1_target = -(p_pinion_w / abs(w1))
    t2_target = +(p_wheel_w / abs(w2))

    times = [round(0.02 * k, 4) for k in range(1, int(round(end_time_s / 0.02)) + 1)]
    pin_series = []
    whl_series = []
    for t in times:
        # Transient spike before 0.20 s should not affect steady window [0.20, 0.50]
        scale = 3.0 if t < 0.15 else 1.0
        pin_series.append([t, [0.0, 0.0, 0.0], t1_target * scale, [0.0, 0.0, t1_target * scale]])
        whl_series.append([t, [0.0, 0.0, 0.0], t2_target * scale, [0.0, 0.0, t2_target * scale]])

    scene_rec: dict = {
        "end_time_s": end_time_s,
        "initial_state": {"fluid_particles": n_fluid},
        "acceptance": {
            "pass": acceptance_pass,
            "finite": True,
            "pose_ok": True,
            "fluid_deeper_than_spacing_inside_bodies": 0,
        },
        "fluid_inside_housing_walls_end": {"inside": housing_inside, "deeper_than_spacing": 0, "max_depth_m": 0.0},
        "performance": {"elapsed_s": 180.0, "peak_device_memory_mib": vram_mib},
        "wall_map_guard": {
            "wall_groups": ["housing", "pinion", "wheel"],
            "uses": 610,
            "uses_per_step": 0.61,
            "share_of_liquid_per_step": 610.0 / (1000.0 * max(n_fluid, 1)),
            "liquid_particles_ever_put_back": guard_ever_put_back,
            "most_uses_of_one_particle": 12,
            "totals": [
                {"uses": 10, "impulse_n_s": [0.0, 0.0, 0.0], "moment_origin_nm_s": [0.0, 0.0, 0.0], "energy_j": 0.0, "moved_m": 0.0},
                {"uses": 200, "impulse_n_s": [guard_impulse_ns * 0.3, 0.0, 0.0], "moment_origin_nm_s": [0.0, 0.0, 0.0], "energy_j": 0.0, "moved_m": 0.0},
                {"uses": 400, "impulse_n_s": [guard_impulse_ns * 0.7, 0.0, 0.0], "moment_origin_nm_s": [0.0, 0.0, 0.0], "energy_j": 0.0, "moved_m": 0.0},
            ],
        },
        "body_loads": {
            "bodies": [
                {"label": "pinion", "series": pin_series},
                {"label": "wheel", "series": whl_series},
            ]
        },
    }
    if runaway_count is not None:
        scene_rec["circulation"] = {
            "ledger_closes_every_step": True,
            "stopped": None,
            "excluded_oil": {"particles": runaway_count, "share": runaway_count / n_fluid},
        }
    return {"case": sc_case, "scene": scene_rec}


def write_synthetic_state_bin(path: pathlib.Path, t_s: float, n: int = 200) -> None:
    rng = np.random.default_rng(42 + int(round(t_s * 1000)))
    arr = np.zeros((n, 7), dtype="<f4")
    arr[:, 0] = rng.uniform(0.01, 0.25, size=n)
    arr[:, 1] = rng.uniform(0.005, 0.055, size=n)
    arr[:, 2] = rng.uniform(0.005, 0.051, size=n)
    arr[:, 3] = rng.uniform(-1.0, 1.0, size=n)
    arr[:, 4] = rng.uniform(-1.0, 1.0, size=n)
    arr[:, 5] = rng.uniform(-0.2, 0.2, size=n)
    header = struct.pack("<2d", float(n), float(t_s))
    path.write_bytes(header + arr.tobytes())


class TestM1036Analyse(unittest.TestCase):
    def test_op11_within_1sd_and_pinion_share(self) -> None:
        rec = make_synthetic_record("OP-11", p_pinion_w=16.0, p_wheel_w=84.0)
        res = analyse.analyse_run(rec, op_id="OP-11")
        self.assertTrue(res["health"]["health_pass"])
        self.assertAlmostEqual(res["power_w"]["pinion"], 16.0, places=6)
        self.assertAlmostEqual(res["power_w"]["wheel"], 84.0, places=6)
        self.assertAlmostEqual(res["power_w"]["total"], 100.0, places=6)
        self.assertAlmostEqual(res["power_w"]["pinion_share"], 0.16, places=6)
        self.assertTrue(res["power_w"]["pinion_share_ok"])
        self.assertEqual(res["fig7"]["band_status"], "within_1sd")
        self.assertAlmostEqual(res["fig7"]["z_score"], (100.0 - 98.9) / 21.5, places=6)
        self.assertEqual(analyse.compute_verdict([res]), "pass_primary_within_1sd")

    def test_op11_band_transitions(self) -> None:
        # within_2sd: 98.9 + 1.5 * 21.5 = 131.15 W
        r2 = analyse.analyse_run(make_synthetic_record("OP-11", p_pinion_w=21.15, p_wheel_w=110.0), op_id="OP-11")
        self.assertEqual(r2["fig7"]["band_status"], "within_2sd")
        self.assertEqual(analyse.compute_verdict([r2]), "pass_primary_within_2sd")
        # outside_2sd: 160 W -> z = +2.84
        r3 = analyse.analyse_run(make_synthetic_record("OP-11", p_pinion_w=30.0, p_wheel_w=130.0), op_id="OP-11")
        self.assertEqual(r3["fig7"]["band_status"], "outside_2sd")
        self.assertEqual(analyse.compute_verdict([r3]), "pass_health_outside_band")

    def test_op03_qualitative_only(self) -> None:
        rec = make_synthetic_record("OP-03", p_pinion_w=0.4, p_wheel_w=1.6, end_time_s=1.0)
        res = analyse.analyse_run(rec, op_id="OP-03")
        self.assertTrue(res["health"]["health_pass"])
        self.assertEqual(res["fig7"]["band_status"], "qualitative_only")
        self.assertIsNone(res["fig7"]["z_score"])

    def test_csv_override_parsing(self) -> None:
        rec = make_synthetic_record("OP-10", p_pinion_w=1.0, p_wheel_w=1.0)
        w1 = abs(rec["case"]["bodies"][0]["omega_rad_s"])
        w2 = abs(rec["case"]["bodies"][1]["omega_rad_s"])
        with tempfile.TemporaryDirectory() as td:
            p_csv = pathlib.Path(td) / "pinion.csv"
            w_csv = pathlib.Path(td) / "wheel.csv"
            p_lines = ["t_s,torque_nm"] + [f"{0.20 + 0.02*k:.2f},{-5.0 / w1:.8f}" for k in range(16)]
            w_lines = ["t_s,body,torque_about_axis_nm"] + [f"{0.20 + 0.02*k:.2f},wheel,{20.0 / w2:.8f}" for k in range(16)]
            p_csv.write_text("\n".join(p_lines) + "\n", encoding="utf-8")
            w_csv.write_text("\n".join(w_lines) + "\n", encoding="utf-8")
            res = analyse.analyse_run(rec, op_id="OP-10", torque_csvs={"pinion": p_csv, "wheel": w_csv})
        self.assertAlmostEqual(res["power_w"]["total"], 25.0, places=5)
        self.assertAlmostEqual(res["power_w"]["pinion_share"], 0.20, places=5)
        self.assertEqual(res["fig7"]["band_status"], "within_1sd")

    def test_health_gate_failures(self) -> None:
        # Housing leak
        r_leak = analyse.analyse_run(make_synthetic_record("OP-11", housing_inside=3), op_id="OP-11")
        self.assertFalse(r_leak["health"]["health_pass"])
        self.assertFalse(r_leak["health"]["checks"]["housing_inside_zero"])
        self.assertEqual(analyse.compute_verdict([r_leak]), "fail_health")

        # VRAM > 12 GB
        r_vram = analyse.analyse_run(make_synthetic_record("OP-11", vram_mib=13000.0), op_id="OP-11")
        self.assertFalse(r_vram["health"]["checks"]["vram_le_12gb"])

        # Runaway share > 1%
        r_run = analyse.analyse_run(make_synthetic_record("OP-11", n_fluid=10000, runaway_count=200), op_id="OP-11")
        self.assertFalse(r_run["health"]["checks"]["runaways_le_1pct"])

        # Guard ever_put_back > 15%
        r_guard = analyse.analyse_run(make_synthetic_record("OP-11", n_fluid=1000, guard_ever_put_back=200), op_id="OP-11")
        self.assertFalse(r_guard["health"]["checks"]["guard_healthy"])
        self.assertEqual(r_guard["health"]["guard"]["ever_put_back"], 200)

        # Guard impulse ratio > 5% (verifies totals[*].impulse_n_s parsing)
        r_imp = analyse.analyse_run(make_synthetic_record("OP-11", guard_impulse_ns=5.0), op_id="OP-11")
        self.assertFalse(r_imp["health"]["checks"]["guard_healthy"])
        self.assertGreater(r_imp["health"]["guard"]["impulse_ratio_upper"], 0.05)

        # Missing or malformed wall_map_guard when enabled must fail guard_healthy
        rec_missing = make_synthetic_record("OP-11")
        del rec_missing["scene"]["wall_map_guard"]
        r_miss = analyse.analyse_run(rec_missing, op_id="OP-11")
        self.assertFalse(r_miss["health"]["checks"]["guard_healthy"])

        rec_bad = make_synthetic_record("OP-11")
        del rec_bad["scene"]["wall_map_guard"]["totals"][0]["impulse_n_s"]
        r_bad = analyse.analyse_run(rec_bad, op_id="OP-11")
        self.assertFalse(r_bad["health"]["checks"]["guard_healthy"])

    def test_cli_and_six_panel_slice_rendering(self) -> None:
        rec = make_synthetic_record("OP-11", p_pinion_w=16.0, p_wheel_w=84.0)
        with tempfile.TemporaryDirectory() as td:
            run_dir = pathlib.Path(td) / "op11_run"
            run_dir.mkdir()
            (run_dir / "record.json").write_text(json.dumps(rec), encoding="utf-8")
            write_synthetic_state_bin(run_dir / "state_000.bin", 0.10)
            write_synthetic_state_bin(run_dir / "state_001.bin", 0.30)
            write_synthetic_state_bin(run_dir / "state_002.bin", 0.50)
            out_json = run_dir / "analysis.json"
            out_png = run_dir / "slices.png"
            subprocess.run(
                [
                    sys.executable,
                    str(HERE / "analyse.py"),
                    "--run-dir", str(run_dir),
                    "--op", "OP-11",
                    "--out-json", str(out_json),
                    "--render-slices", str(out_png),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["verdict"], "pass_primary_within_1sd")
            self.assertEqual(data["slices_png"], "slices.png")
            self.assertTrue(out_png.exists() and out_png.stat().st_size > 5000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
