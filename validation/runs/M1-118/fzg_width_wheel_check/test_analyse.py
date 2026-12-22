#!/usr/bin/env python3
"""Unit tests for M1-118 Decision 0033 §7 fzg_width_wheel_check (build_cases.py & analyse.py)."""
from __future__ import annotations

import json
import pathlib
import struct
import sys
import tempfile
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyse  # noqa: E402
import build_cases  # noqa: E402


def write_synthetic_psstate(
    path: pathlib.Path,
    step: int,
    time_s: float,
    ys: list[float],
    *,
    xs: list[float] | None = None,
    zs: list[float] | None = None,
    removed: list[int] | None = None,
) -> None:
    """Write a minimal valid PSSTATE format-2 binary file with N fluid particles."""
    n = len(ys)
    if removed is None:
        removed = [0] * n
    header = json.dumps({"step": step, "time_s": time_s, "host_arrays": 0}).encode("utf-8")
    parts = [b"PSSTATE\0", struct.pack("<IQ", 2, len(header)), header]
    x_arr = np.full(n, 0.130, dtype="<f8") if xs is None else np.asarray(xs, dtype="<f8")
    y_arr = np.asarray(ys, dtype="<f8")
    z_arr = np.full(n, 0.028, dtype="<f8") if zs is None else np.asarray(zs, dtype="<f8")
    v0 = np.zeros(n, dtype="<f8")
    rho = np.full(n, 864.0, dtype="<f8")
    for arr in (x_arr, y_arr, z_arr, v0, v0, v0, rho):
        parts.append(struct.pack("<IQ", 8, n))
        parts.append(arr.tobytes())
    rem = np.asarray(removed, dtype="<u4")
    parts.append(struct.pack("<IQ", 4, n))
    parts.append(rem.tobytes())
    parts.append(b"\x00" * 8)
    path.write_bytes(b"".join(parts))


def write_synthetic_run(
    out_dir: pathlib.Path,
    entry: dict,
    torque_val: float,
    oil_frac: float,
    *,
    ramp_torque_val: float | None = None,
    pass_flag: bool = True,
) -> None:
    cid = entry["id"]
    run_dir = out_dir / cid
    states_dir = run_dir / "states"
    states_dir.mkdir(parents=True, exist_ok=True)

    avg_from = float(entry["average_from_s"])
    t_end = float(entry["end_time_s"])
    r0, r1 = entry["ramp_window_s"]
    rtq = torque_val * 3.0 if ramp_torque_val is None else ramp_torque_val
    series = []
    for k in range(51):
        t = t_end * k / 50.0
        val = rtq if (r0 - 1e-12 <= t <= r1 + 1e-12) else torque_val
        series.append([t, [0.0, 0.0, 0.0], -val, [0.0, 0.0, -val]])

    rec = {
        "code_revision": "testrev",
        "device": {"name": "Synthetic A2000"},
        "scene": {
            "steps": 1000,
            "dt_s": t_end / 1000.0,
            "end_time_s": t_end,
            "max_speed_m_s": entry["v_tip_m_s"] * 1.1,
            "guard_speed_m_s": entry["c0_m_s"] * 0.2,
            "initial_state": {"fluid_particles": 100},
            "acceptance": {"pass": pass_flag},
            "performance": {"elapsed_s": 12.5, "steps_per_s": 80.0, "peak_device_memory_mib": 128.0},
            "body_loads": {"bodies": [{"label": "wheel", "series": series}]},
            "wall_map": {"bytes": 1024 * 1024},
            "wall_map_guard": {
                "totals": [
                    {"uses": 1, "impulse_n_s": [0.0001, 0.0, 0.0], "moment_origin_nm_s": [0.0, 0.0, 0.00001]},
                    {"uses": 3, "impulse_n_s": [0.0, 0.0004, 0.0003], "moment_origin_nm_s": [0.0, 0.0, 0.00005]},
                ]
            },
        },
    }
    (run_dir / "record.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")

    n_above = int(round(100 * oil_frac))
    ys = [0.110] * n_above + [0.040] * (100 - n_above)
    # First state at t=0 with all 100 near gear, subsequent states in steady window
    write_synthetic_psstate(states_dir / "record.state_0000000000.bin", step=0, time_s=0.0, ys=[0.040] * 100)
    for k in range(1, 13):
        t = avg_from + (t_end - avg_from) * (k - 1) / 11.0
        # Put 20 particles far from gear in z (z=0.002) at steady window
        zs = [0.028] * 80 + [0.002] * 20
        write_synthetic_psstate(
            states_dir / f"record.state_{k:010d}.bin", step=500 + k * 40, time_s=t, ys=ys, zs=zs
        )


class FzgWidthWheelCheckTests(unittest.TestCase):
    def test_build_cases_exact_rig_csv_and_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = build_cases.build_all(pathlib.Path(tmp))
            self.assertEqual(len(manifest), 12)
            stages = {m["stage"] for m in manifest}
            self.assertEqual(stages, {1, 2})
            for entry in manifest:
                case = json.loads(pathlib.Path(entry["case_path"]).read_text(encoding="utf-8"))
                sc = case["scene"]
                w = sc["wcsph"]
                g = sc["bodies"][0]["shape"]["involute_gear"]
                self.assertEqual(sc["housing"]["size_m"], [0.260, 0.171, 0.056])
                self.assertEqual(g["centre_m"], [0.130, 0.0855, 0.028])
                self.assertEqual(g["teeth"], 24)
                self.assertAlmostEqual(g["module_m"], 0.0045)
                self.assertAlmostEqual(g["pressure_angle_deg"], 20.0)
                self.assertAlmostEqual(g["profile_shift"], 0.171)
                self.assertAlmostEqual(g["tip_diameter_m"], 0.1184)
                self.assertAlmostEqual(g["root_diameter_m"], 0.09829)
                self.assertAlmostEqual(g["face_width_m"], 0.014)
                self.assertAlmostEqual(sc["fill_height_m"], 0.0533)
                self.assertAlmostEqual(sc["density_kg_m3"], 864.0)
                self.assertAlmostEqual(w["viscosity_pa_s"], 0.08208)
                self.assertTrue(w["exact_wall_map"])
                self.assertTrue(w["wall_map_corner_convex_only"])
                self.assertTrue(w["wall_map_reach_test"])
                self.assertTrue(w["shift_single_precision"])
                self.assertTrue(w["listless_float4"])
                self.assertFalse(w["wall_map_half"])
                if entry["variant"] == "locked_baseline":
                    self.assertFalse(w["wall_pressure_non_negative"])
                    self.assertEqual(w["viscosity_form"], "morris")
                    self.assertAlmostEqual(w["viscous_cfl"], 0.125)
                elif entry["variant"] == "no_wall_suction":
                    self.assertTrue(w["wall_pressure_non_negative"])
                    self.assertEqual(w["viscosity_form"], "morris")
                elif entry["variant"] == "monaghan_central":
                    self.assertFalse(w["wall_pressure_non_negative"])
                    self.assertEqual(w["viscosity_form"], "monaghan_central")
                    self.assertAlmostEqual(w["viscous_cfl"], 0.05)

    def test_psstate_reader_oil_carried_and_near_gear(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "record.state_0000000010.bin"
            ys = [0.090, 0.100, 0.110] + [0.040] * 7 + [0.120, 0.130]
            zs = [0.028] * 8 + [0.002, 0.054] + [0.028, 0.028]
            rem = [0] * 10 + [1, 1]
            write_synthetic_psstate(p, step=10, time_s=0.04, ys=ys, zs=zs, removed=rem)
            hdr, fluid = analyse.read_psstate(p)
            self.assertEqual(hdr["step"], 10)
            self.assertEqual(len(fluid), 10)
            self.assertAlmostEqual(analyse.compute_oil_carried_fraction(fluid, 0.0855), 0.30, places=6)
            # First 8 active particles are at z=0.028 and r <= 0.0455 <= 0.0592 + 0.003; last 2 active are at z=0.002/0.054
            self.assertEqual(analyse.compute_near_gear_count(fluid, 0.001), 8)

    def test_verdict_pass_and_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "run"
            rep1 = pathlib.Path(tmp) / "rep1"
            rep2 = pathlib.Path(tmp) / "rep2"
            manifest = build_cases.build_all(out_dir)
            for entry in manifest:
                base_t = 0.25 if entry["op"] == "op11" else 0.04
                base_o = 0.35 if entry["op"] == "op11" else 0.12
                if entry["variant"] == "no_wall_suction":
                    write_synthetic_run(out_dir, entry, base_t * 1.02, base_o * 0.96)
                elif entry["variant"] == "monaghan_central":
                    factor = 1.08 if entry["dp_mm"] == 2.0 else 1.03
                    write_synthetic_run(out_dir, entry, base_t * factor, base_o * 1.01)
                else:
                    write_synthetic_run(out_dir, entry, base_t, base_o)

            rc1 = analyse.judge(out_dir, rep1, None, False)
            rc2 = analyse.judge(out_dir, rep2, None, False)
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            for fname in ("result.json", "table.md", "SUMMARY.md"):
                self.assertEqual(
                    (rep1 / fname).read_bytes(),
                    (rep2 / fname).read_bytes(),
                    f"{fname} must be byte-identical across consecutive runs",
                )
            res = json.loads((rep1 / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["verdict"]["verdict"], "pass_op11_suction_insensitive")
            self.assertTrue(res["verdict"]["primary_op11_pass"])
            self.assertTrue(res["verdict"]["secondary_op03_pass"])
            self.assertTrue(res["verdict"]["monaghan_central_resolution"]["op11"]["shrinks_with_resolution"])
            self.assertEqual(len(res["raw_sha256"]), 12)
            r0 = res["runs"][0]
            self.assertAlmostEqual(r0["power_w"], r0["torque"]["mean_abs_nm"] * r0["omega_rad_s"], places=6)
            self.assertAlmostEqual(r0["torque"]["ramp_to_steady_ratio"], 3.0, places=4)
            self.assertAlmostEqual(r0["oil_carried"]["near_gear_drop_pct"], -20.0, places=4)

    def test_verdict_op11_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "run"
            rep = pathlib.Path(tmp) / "rep"
            manifest = build_cases.build_all(out_dir)
            for entry in manifest:
                base_t = 0.25 if entry["op"] == "op11" else 0.04
                base_o = 0.35 if entry["op"] == "op11" else 0.12
                if entry["variant"] == "no_wall_suction" and entry["op"] == "op11" and entry["dp_mm"] == 1.0:
                    write_synthetic_run(out_dir, entry, base_t * 0.90, base_o)
                else:
                    write_synthetic_run(out_dir, entry, base_t, base_o)
            analyse.judge(out_dir, rep, None, False)
            res = json.loads((rep / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["verdict"]["verdict"], "fail_op11_suction_sensitive")
            self.assertFalse(res["verdict"]["primary_op11_pass"])

    def test_verdict_incomplete_or_unhealthy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "run"
            rep = pathlib.Path(tmp) / "rep"
            manifest = build_cases.build_all(out_dir)
            for entry in manifest:
                base_t = 0.25 if entry["op"] == "op11" else 0.04
                base_o = 0.00 if (entry["op"] == "op03" and entry["dp_mm"] == 1.0) else 0.35
                write_synthetic_run(out_dir, entry, base_t, base_o)
            analyse.judge(out_dir, rep, None, False)
            res = json.loads((rep / "result.json").read_text(encoding="utf-8"))
            self.assertFalse(res["verdict"]["all_healthy"])
            self.assertEqual(res["verdict"]["verdict"], "incomplete_or_unhealthy")


if __name__ == "__main__":
    unittest.main(verbosity=2)
