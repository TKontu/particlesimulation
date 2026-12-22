#!/usr/bin/env python3
"""Unit tests for M1-118 Decision 0033 §7 toothed_wheel_check (build_cases.py & analyse.py)."""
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
    removed: list[int] | None = None,
) -> None:
    """Write a minimal valid PSSTATE format-2 binary file with N fluid particles."""
    n = len(ys)
    if removed is None:
        removed = [0] * n
    header = json.dumps({"step": step, "time_s": time_s, "host_arrays": 0}).encode("utf-8")
    parts = [b"PSSTATE\0", struct.pack("<IQ", 2, len(header)), header]
    xs = np.full(n, 0.09, dtype="<f8")
    y_arr = np.asarray(ys, dtype="<f8")
    zs = np.full(n, 0.015, dtype="<f8")
    v0 = np.zeros(n, dtype="<f8")
    rho = np.full(n, 864.0, dtype="<f8")
    for arr in (xs, y_arr, zs, v0, v0, v0, rho):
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
    pass_flag: bool = True,
) -> None:
    cid = entry["id"]
    run_dir = out_dir / cid
    states_dir = run_dir / "states"
    states_dir.mkdir(parents=True, exist_ok=True)

    avg_from = float(entry["average_from_s"])
    t_end = float(entry["end_time_s"])
    series = []
    for k in range(41):
        t = t_end * k / 40.0
        series.append([t, [0.0, 0.0, 0.0], -torque_val, [0.0, 0.0, -torque_val]])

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
    ys = [0.100] * n_above + [0.030] * (100 - n_above)
    for k in range(12):
        t = avg_from + (t_end - avg_from) * k / 11.0
        write_synthetic_psstate(states_dir / f"record.state_{k:010d}.bin", step=500 + k * 40, time_s=t, ys=ys)


class ToothedWheelCheckTests(unittest.TestCase):
    def test_build_cases_schema_and_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = build_cases.build_all(pathlib.Path(tmp))
            self.assertEqual(len(manifest), 12)
            for entry in manifest:
                case = json.loads(pathlib.Path(entry["case_path"]).read_text(encoding="utf-8"))
                sc = case["scene"]
                w = sc["wcsph"]
                g = sc["bodies"][0]["shape"]["involute_gear"]
                self.assertEqual(sc["housing"]["size_m"], [0.180, 0.160, 0.030])
                self.assertEqual(g["centre_m"], [0.090, 0.080, 0.015])
                self.assertEqual(g["teeth"], 24)
                self.assertAlmostEqual(g["module_m"], 0.0045)
                self.assertAlmostEqual(g["tip_diameter_m"], 0.1184)
                self.assertAlmostEqual(g["root_diameter_m"], 0.09829)
                self.assertAlmostEqual(g["face_width_m"], 0.014)
                self.assertAlmostEqual(sc["fill_height_m"], 0.0478)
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

    def test_psstate_reader_and_oil_carried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "record.state_0000000010.bin"
            ys = [0.09, 0.10, 0.11] + [0.02] * 7 + [0.12, 0.13]
            rem = [0] * 10 + [1, 1]
            write_synthetic_psstate(p, step=10, time_s=0.04, ys=ys, removed=rem)
            hdr, fluid = analyse.read_psstate(p)
            self.assertEqual(hdr["step"], 10)
            self.assertEqual(len(fluid), 10)
            self.assertAlmostEqual(analyse.compute_oil_carried_fraction(fluid, 0.080), 0.30, places=6)

    def test_verdict_pass_both_and_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "run"
            rep1 = pathlib.Path(tmp) / "rep1"
            rep2 = pathlib.Path(tmp) / "rep2"
            manifest = build_cases.build_all(out_dir)
            for entry in manifest:
                base_t = 0.30 if entry["op"] == "op11" else 0.05
                base_o = 0.40 if entry["op"] == "op11" else 0.15
                if entry["variant"] == "no_wall_suction":
                    write_synthetic_run(out_dir, entry, base_t * 1.01, base_o * 0.97)
                elif entry["variant"] == "monaghan_central":
                    factor = 1.12 if entry["dp_mm"] == 2.0 else 1.05
                    write_synthetic_run(out_dir, entry, base_t * factor, base_o * 1.02)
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
            self.assertEqual(res["verdict"]["verdict"], "pass_both_op11_and_op03")
            self.assertTrue(res["verdict"]["monaghan_central_resolution"]["op11"]["shrinks_with_resolution"])
            self.assertTrue(res["verdict"]["monaghan_central_resolution"]["op03"]["shrinks_with_resolution"])
            # Check power and guard impulse fields
            r0 = res["runs"][0]
            self.assertAlmostEqual(r0["power_w"], r0["torque"]["mean_abs_nm"] * r0["omega_rad_s"], places=6)
            self.assertAlmostEqual(r0["wall_map_guard_impulse_norm_n_s_total"], 0.0006, places=6)

    def test_verdict_op03_sensitive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "run"
            rep = pathlib.Path(tmp) / "rep"
            manifest = build_cases.build_all(out_dir)
            for entry in manifest:
                base_t = 0.30 if entry["op"] == "op11" else 0.05
                base_o = 0.40 if entry["op"] == "op11" else 0.15
                if entry["variant"] == "no_wall_suction" and entry["op"] == "op03":
                    write_synthetic_run(out_dir, entry, base_t * 0.98, base_o * 0.80)
                else:
                    write_synthetic_run(out_dir, entry, base_t, base_o)
            analyse.judge(out_dir, rep, None, False)
            res = json.loads((rep / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["verdict"]["verdict"], "pass_op11_op03_sensitive")

    def test_verdict_op11_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "run"
            rep = pathlib.Path(tmp) / "rep"
            manifest = build_cases.build_all(out_dir)
            for entry in manifest:
                base_t = 0.30 if entry["op"] == "op11" else 0.05
                base_o = 0.40 if entry["op"] == "op11" else 0.15
                if entry["variant"] == "no_wall_suction" and entry["op"] == "op11" and entry["dp_mm"] == 1.0:
                    write_synthetic_run(out_dir, entry, base_t * 1.08, base_o)
                else:
                    write_synthetic_run(out_dir, entry, base_t, base_o)
            analyse.judge(out_dir, rep, None, False)
            res = json.loads((rep / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["verdict"]["verdict"], "fail_op11_suction_sensitive")

    def test_verdict_stage_failed_on_trivial_baseline_oil(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "run"
            rep = pathlib.Path(tmp) / "rep"
            manifest = build_cases.build_all(out_dir)
            for entry in manifest:
                base_t = 0.30 if entry["op"] == "op11" else 0.05
                # 0.00% oil_carried -> fails baseline_oil_nontrivial -> stage_failed
                base_o = 0.00 if (entry["op"] == "op03" and entry["dp_mm"] == 1.0) else 0.40
                write_synthetic_run(out_dir, entry, base_t, base_o)
            analyse.judge(out_dir, rep, None, False)
            res = json.loads((rep / "result.json").read_text(encoding="utf-8"))
            self.assertFalse(res["verdict"]["all_healthy"])
            self.assertEqual(res["verdict"]["verdict"], "stage_failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
