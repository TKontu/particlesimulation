#!/usr/bin/env python3
"""Unit tests for M1-035 base_1mm offline prep (build_cases.py, run_base_1mm.py, analyse.py).

LLM-built (R26/A132), not expert-reviewed. Zero GPU, stdlib unittest + synthetic fixtures.
Run via:
  python3 -I -m unittest discover -s validation/runs/M1-035/base_1mm -p "test_*.py" -v
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import unittest
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent


def _load(name: str, path: pathlib.Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


BUILD = _load("test_m1_035_build_cases", HERE / "build_cases.py")
RUNNER = _load("test_m1_035_run_base_1mm", HERE / "run_base_1mm.py")
ANALYSE = _load("test_m1_035_analyse", HERE / "analyse.py")


def make_synthetic_record(
    dp_mm: float,
    *,
    q_mL_s: float = 175.0,
    end_s: float = 3.0,
    n_init: int = 800_000,
    flow_drift_mL_s: float = 0.0,
    level_drift_mm: float = 0.0,
    excluded_total: int = 10,
    tank_inside: int = 0,
    housing_inside: int = 0,
    guard_ever_put_back: int = 1000,
    guard_uses_per_step: float = 10.0,
    peak_vram_mib: float = 2048.0,
    acceptance_pass: bool = True,
    stopped: str | None = None,
    ledger_closes: bool = True,
    sparse: bool = True,
    has_torque: bool = True,
) -> dict[str, Any]:
    """Construct a physically consistent synthetic run record matching solver schema."""
    case_wrapper = BUILD.build_case(dp_mm, sparse=sparse, end_time_s=end_s)
    case = case_wrapper["scene"]
    vp_mL = dp_mm**3 * 1e-3  # mL per particle
    dt_s = 1e-5
    readback_steps = int(case["circulation"]["readback_interval_steps"])  # 50
    step_dt = readback_steps * dt_s  # 0.0005 s -> let's use 0.05 s grid with matching dt_s
    # Keep synthetic series compact (~61 rows for 3.0 s) while satisfying hole check (<= 1.5 * readback * dt_s)
    dt_s = 0.001
    row_dt = readback_steps * dt_s  # 0.05 s
    n_rows = int(round(end_s / row_dt)) + 1
    steps_total = (n_rows - 1) * readback_steps

    # Build piecewise flow rate: q1 on [0, 2.0], q2 on (2.0, end_s] so 1-2 s vs 2-3 s drift = flow_drift_mL_s
    q1 = max(0.0, q_mL_s - flow_drift_mL_s / 2.0)
    q2 = max(0.0, q_mL_s + flow_drift_mL_s / 2.0)

    series: list[list[float | int]] = []
    levels: list[list[Any]] = []
    excl_series: list[list[float | int]] = []
    cum_mL = 0.0
    prev_t = 0.0
    for i in range(n_rows):
        t = round(i * row_dt, 6)
        if i > 0:
            rate = q1 if t <= 2.0 + 1e-9 else q2
            cum_mL += rate * (t - prev_t)
        counted = int(round(cum_mL / vp_mL))
        series.append([t, counted])
        # Near-wall level in m: 0.078 at t=0, drops to 0.074 in 1-2 s and 0.074 + level_drift_mm*1e-3 in 2-3 s
        if i == 0:
            nw = 0.078
        elif t < 2.0 - 1e-9:
            nw = 0.074
        else:
            nw = 0.074 + level_drift_mm * 1e-3
        levels.append([t, [nw, 0.077]])
        excl_n = int(round(excluded_total * (t / end_s))) if end_s > 0 else 0
        excl_series.append([t, excl_n])
        prev_t = t

    final_counted = int(series[-1][1])
    body_loads: dict[str, Any] = {"bodies": []}
    if has_torque:
        body_loads["bodies"].append({"label": "disk", "series": [[0.1, 0.11], [end_s, 0.105]]})

    return {
        "code_revision": "deadbeef1234",
        "case": case,
        "scene": {
            "fluid_particles": n_init,
            "dt_s": dt_s,
            "steps": steps_total,
            "steps_done": steps_total,
            "max_speed_m_s": 8.2,
            "guard_speed_m_s": 10.0,
            "acceptance": {"pass": acceptance_pass},
            "device": {"name": "NVIDIA RTX A2000 12GB"},
            "device_memory": {"peak_device_memory_mib": peak_vram_mib},
            "performance": {"elapsed_s": 3600.0 * (dp_mm**-2)},
            "fluid_inside_bodies_end": [
                {"label": "disk", "inside": 2, "deeper_than_spacing": 0},
                {"label": "collector_tank", "inside": tank_inside, "deeper_than_spacing": 0},
            ],
            "fluid_inside_housing_walls_end": {
                "inside": housing_inside,
                "deeper_than_spacing": 0,
                "max_depth_m": 0.0,
            },
            "wall_map_guard": {
                "uses": int(round(guard_uses_per_step * steps_total)),
                "uses_per_step": guard_uses_per_step,
                "liquid_particles_ever_put_back": guard_ever_put_back,
                "most_uses_of_one_particle": 15,
            },
            "body_loads": body_loads,
            "circulation": {
                "stopped": stopped,
                "ledger_closes_every_step": ledger_closes,
                "ids_unique": True,
                "ledger": {
                    "initial": n_init,
                    "drained": final_counted,
                    "excluded": excluded_total,
                    "max_escaped": 0,
                    "emit_deficit": 0,
                    "max_abs_residual": 0 if ledger_closes else 1,
                    "steps_not_closing": 0 if ledger_closes else 1,
                    "steps_checked": steps_total,
                },
                "series": series,
                "levels": levels,
                "excluded_oil": {"series": excl_series},
            },
        },
    }


class TestBuildCases(unittest.TestCase):
    def test_geometry_and_cuda_floor_invariants(self) -> None:
        for dp in (2.0, 1.5, 1.0):
            case_obj = BUILD.build_case(dp, sparse=True)
            scene = case_obj["scene"]
            role_name, _ = BUILD.VERDICT.role(scene)
            self.assertEqual(role_name, "base")
            self.assertEqual(scene["housing"]["size_m"], [0.394, 0.266, 0.104])
            self.assertAlmostEqual(scene["fill_height_m"], 0.078)
            self.assertEqual(scene["max_particles"], 10_000_000)
            self.assertAlmostEqual(scene["spacing_m"], dp / 1000.0)
            wcsph = scene["wcsph"]
            self.assertEqual(wcsph["reorder_every"], 1000)
            self.assertEqual(wcsph["cfl"], 0.41)
            self.assertEqual(wcsph["shift_interval_steps"], 3)
            self.assertTrue(wcsph["shift_single_precision"])
            self.assertTrue(wcsph["wall_map_corner_convex_only"])
            self.assertTrue(wcsph["wall_map_reach_test"])
            self.assertTrue(wcsph["wall_map_half"])
            self.assertTrue(wcsph["wall_map_fast_f32"])
            self.assertTrue(wcsph["listless_float4"])
            self.assertTrue(wcsph["listless_slim_f32"])
            self.assertEqual(wcsph["riemann_dissipation_min_beta"], 0.5)
            self.assertEqual(wcsph["riemann_dissipation_gravity_cut"], 0.018)
            self.assertEqual(wcsph["riemann_dissipation_froude_scale"], 40.0)
            self.assertTrue(wcsph["wall_map_sparse"])
            self.assertNotIn("wall_map_pinch_relief", wcsph)

    def test_sparse_vs_no_sparse_and_pinch_relief(self) -> None:
        c_no_sparse = BUILD.build_case(1.0, sparse=False)
        self.assertNotIn("wall_map_sparse", c_no_sparse["scene"]["wcsph"])
        c_pinch = BUILD.build_case(1.0, sparse=True, pinch_relief=True)
        self.assertTrue(c_pinch["scene"]["wcsph"]["wall_map_pinch_relief"])

    def test_validation_errors(self) -> None:
        with self.assertRaises(ValueError):
            BUILD.build_case(3.0)
        with self.assertRaises(ValueError):
            BUILD.build_case(0.5)
        with self.assertRaises(ValueError):
            BUILD.build_case(1.0, end_time_s=0.0)
        with self.assertRaises(ValueError):
            BUILD.build_case(1.0, scheme={"end_time_s": 1.0})

    def test_cli_build_all_and_single_dp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = BUILD.main(["--out-dir", str(out_dir), "--no-sparse"])
            self.assertEqual(rc, 0)
            for name in ("base_2mm.json", "base_1.5mm.json", "base_1mm.json"):
                self.assertTrue((out_dir / name).exists())
                loaded = json.loads((out_dir / name).read_text())
                self.assertNotIn("wall_map_sparse", loaded["scene"]["wcsph"])

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = BUILD.main(["--out-dir", str(out_dir), "--dp-mm", "1.0", "--sparse"])
            self.assertEqual(rc, 0)
            self.assertEqual([p.name for p in sorted(out_dir.iterdir())], ["base_1mm.json"])


class TestRunBase1mm(unittest.TestCase):
    def test_dry_run_plan(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = RUNNER.main(["--dry-run"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("base_2mm", out)
        self.assertIn("base_1.5mm", out)
        self.assertIn("base_1mm/leg1", out)
        self.assertIn("base_1mm/leg2", out)
        self.assertIn("base_1mm/leg3", out)
        self.assertIn("base_1mm/leg4", out)
        self.assertIn("0.30", out)
        self.assertIn("1.00", out)
        self.assertIn("2.00", out)
        self.assertIn("3.00", out)
        self.assertIn("--save-every 0.05", out)
        self.assertIn("MANDATORY LEG-1 0.30s SAFETY GATE", out)

    def test_find_latest_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            self.assertIsNone(RUNNER.find_latest_state(d))
            (d / "leg1_0.30s.state_0000053658.bin").write_bytes(b"a")
            (d / "leg2_1.00s.state_0000178862.bin").write_bytes(b"b")
            (d / "leg1_0.30s.state_0000040000.bin").write_bytes(b"c")
            latest = RUNNER.find_latest_state(d)
            self.assertIsNotNone(latest)
            assert latest is not None
            self.assertEqual(latest.name, "leg2_1.00s.state_0000178862.bin")

    def test_leg1_health_pass_and_fail_branches(self) -> None:
        # PASS with normal crossings
        ok = make_synthetic_record(1.0, q_mL_s=80.0, end_s=0.30, n_init=2_757_248)
        res = RUNNER.check_leg1_health(ok)
        self.assertTrue(res["pass"], res["reasons"])

        # PASS with 0 window crossings at 0.30 s if tank_inside <= 0.05% * N_init and finite disk torque present
        ok_zero_cross = make_synthetic_record(1.0, q_mL_s=0.0, end_s=0.30, n_init=2_757_248, tank_inside=10, has_torque=True)
        res0 = RUNNER.check_leg1_health(ok_zero_cross)
        self.assertTrue(res0["pass"], res0["reasons"])

        # FAIL: stopped early
        bad = make_synthetic_record(1.0, end_s=0.30, stopped="speed guard")
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: acceptance.pass == False
        bad = make_synthetic_record(1.0, end_s=0.30, acceptance_pass=False)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: ledger does not close
        bad = make_synthetic_record(1.0, end_s=0.30, ledger_closes=False)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: housing wall leak
        bad = make_synthetic_record(1.0, end_s=0.30, housing_inside=1)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: tank leak exceeds both 1% of counted and 0.05% of N_init
        bad = make_synthetic_record(1.0, q_mL_s=10.0, end_s=0.30, n_init=100_000, tank_inside=500)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: runaway limit (> 1.0% of N_init)
        bad = make_synthetic_record(1.0, end_s=0.30, n_init=100_000, excluded_total=1001)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: wall_map_guard ever_put_back > 1.0% of N_init
        bad = make_synthetic_record(1.0, end_s=0.30, n_init=100_000, guard_ever_put_back=1001)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: wall_map_guard uses_per_step > 0.02% of N_init
        bad = make_synthetic_record(1.0, end_s=0.30, n_init=100_000, guard_uses_per_step=25.0)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: VRAM > 12,288 MiB
        bad = make_synthetic_record(1.0, end_s=0.30, peak_vram_mib=12500.0)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

        # FAIL: neither window crossing nor finite torque
        bad = make_synthetic_record(1.0, q_mL_s=0.0, end_s=0.30, has_torque=False)
        self.assertFalse(RUNNER.check_leg1_health(bad)["pass"])

    def test_cli_check_leg1_health(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p_ok = pathlib.Path(td) / "ok.json"
            p_bad = pathlib.Path(td) / "bad.json"
            p_ok.write_text(json.dumps(make_synthetic_record(1.0, end_s=0.30)))
            p_bad.write_text(json.dumps(make_synthetic_record(1.0, end_s=0.30, housing_inside=3)))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(RUNNER.main(["--check-leg1-health", str(p_ok)]), 0)
                self.assertEqual(RUNNER.main(["--check-leg1-health", str(p_bad)]), 1)


class TestAnalyse(unittest.TestCase):
    def test_agrees_base_band(self) -> None:
        recs = [
            ("base_2mm/record.json", make_synthetic_record(2.0, q_mL_s=160.0)),
            ("base_1.5mm/record.json", make_synthetic_record(1.5, q_mL_s=170.0)),
            ("base_1mm/record.json", make_synthetic_record(1.0, q_mL_s=175.0)),
        ]
        summary = ANALYSE.analyse_records(recs, historical_15mm_q=64.2937)
        self.assertEqual(summary["verdict"], "agrees_base_band")
        u = summary["uncertainty"]
        self.assertAlmostEqual(u["U_num_mL_s"], 10.0, places=2)
        self.assertAlmostEqual(u["E_1mm_mL_s"], -2.5, places=2)
        self.assertFalse(u["U_in_included"])

    def test_does_not_agree_base(self) -> None:
        recs = [
            ("base_2mm/record.json", make_synthetic_record(2.0, q_mL_s=68.0)),
            ("base_1.5mm/record.json", make_synthetic_record(1.5, q_mL_s=65.0)),
            ("base_1mm/record.json", make_synthetic_record(1.0, q_mL_s=64.0)),
        ]
        summary = ANALYSE.analyse_records(recs, historical_15mm_q=64.2937)
        self.assertEqual(summary["verdict"], "does_not_agree_base")
        self.assertAlmostEqual(summary["uncertainty"]["U_num_mL_s"], 2.0, places=2)

    def test_gap_closed_partial_and_non_monotonic_u_num(self) -> None:
        # Non-monotonic (2.0 -> 1.5 -> 1.0): 150 -> 100 -> 110 has 2*|110-100|=20 vs full range 50 -> U_num = 50
        u_num, desc = ANALYSE.compute_u_num(150.0, 100.0, 110.0)
        self.assertAlmostEqual(u_num, 50.0, places=6)
        self.assertIn("non-monotonic", desc)

        recs = [
            ("base_2mm/record.json", make_synthetic_record(2.0, q_mL_s=60.0)),
            ("base_1.5mm/record.json", make_synthetic_record(1.5, q_mL_s=70.0)),
            ("base_1mm/record.json", make_synthetic_record(1.0, q_mL_s=130.0)),
        ]
        summary = ANALYSE.analyse_records(recs, historical_15mm_q=64.2937)
        self.assertEqual(summary["verdict"], "gap_closed_partial")

    def test_not_steady_and_fail_health(self) -> None:
        recs_ns = [
            ("base_2mm/record.json", make_synthetic_record(2.0, q_mL_s=110.0)),
            ("base_1.5mm/record.json", make_synthetic_record(1.5, q_mL_s=80.0)),
            ("base_1mm/record.json", make_synthetic_record(1.0, q_mL_s=140.0, flow_drift_mL_s=20.0)),
        ]
        self.assertEqual(ANALYSE.analyse_records(recs_ns)["verdict"], "not_steady")

        # 2.5% ever_put_back at 3.0 s passes duration-scaled 3.0% limit (2026-12-24 amendment)
        recs_scaled_ok = [
            ("base_2mm/record.json", make_synthetic_record(2.0, q_mL_s=160.0, n_init=100_000, guard_ever_put_back=2_500)),
            ("base_1.5mm/record.json", make_synthetic_record(1.5, q_mL_s=170.0, n_init=100_000, guard_ever_put_back=1_500)),
            ("base_1mm/record.json", make_synthetic_record(1.0, q_mL_s=175.0, n_init=100_000, guard_ever_put_back=1_000)),
        ]
        self.assertEqual(ANALYSE.analyse_records(recs_scaled_ok)["verdict"], "agrees_base_band")

        # > 3.0% ever_put_back at 3.0 s fails health
        recs_fh = [
            ("base_2mm/record.json", make_synthetic_record(2.0, q_mL_s=110.0)),
            ("base_1.5mm/record.json", make_synthetic_record(1.5, q_mL_s=80.0)),
            ("base_1mm/record.json", make_synthetic_record(1.0, q_mL_s=140.0, n_init=100_000, guard_ever_put_back=3_500)),
        ]
        self.assertEqual(ANALYSE.analyse_records(recs_fh)["verdict"], "fail_health")

        # Scheme mismatch between spacings must also fail_health
        r2 = make_synthetic_record(2.0, q_mL_s=160.0, sparse=True)
        r15 = make_synthetic_record(1.5, q_mL_s=170.0, sparse=False)
        r10 = make_synthetic_record(1.0, q_mL_s=175.0, sparse=True)
        s_mismatch = ANALYSE.analyse_records([("2", r2), ("1.5", r15), ("1", r10)])
        self.assertEqual(s_mismatch["verdict"], "fail_health")
        self.assertTrue(any("scheme/geometry mismatch" in r for r in s_mismatch["reasons"]))

    def test_m1_084_ratio_manifest_determinism_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            raw_dir = pathlib.Path(td) / "raw"
            out_dir = pathlib.Path(td) / "out"
            raw_dir.mkdir()
            small_file = raw_dir / "small.txt"
            small_file.write_bytes(b"x" * 1024)
            big_file = raw_dir / "base_1mm" / "state_big.bin"
            big_file.parent.mkdir(parents=True)
            payload = b"0123456789abcdef" * 8000  # 128 kB > 100 kB
            big_file.write_bytes(payload)

            recs = [
                ("base_2mm/record.json", make_synthetic_record(2.0, q_mL_s=160.0, excluded_total=12)),
                ("base_1.5mm/record.json", make_synthetic_record(1.5, q_mL_s=170.0, excluded_total=20)),
                ("base_1mm/record.json", make_synthetic_record(1.0, q_mL_s=175.0, excluded_total=30)),
            ]
            s1 = ANALYSE.analyse_records(recs, raw_dir=raw_dir, historical_15mm_q=64.2937)
            s2 = ANALYSE.analyse_records(copy.deepcopy(recs), raw_dir=raw_dir, historical_15mm_q=64.2937)
            self.assertEqual(json.dumps(s1, sort_keys=True), json.dumps(s2, sort_keys=True))

            # Verify M1-084 removed/collected ratio present and > 0
            r10 = next(r for r in s1["runs"] if r["spacing_mm"] == 1.0)
            rc = r10["removed_and_collected"]
            self.assertIsNotNone(rc["whole_run"]["removed_over_collected"])
            self.assertIsNotNone(rc["steady_window"]["removed_over_collected"])
            self.assertGreater(rc["steady_window"]["removed_over_collected"], 0.0)

            # Verify SHA-256 manifest only includes > 100 kB file with exact digest
            self.assertEqual(len(s1["raw_sha256_manifest"]), 1)
            entry = s1["raw_sha256_manifest"][0]
            self.assertEqual(entry["rel_path"], "base_1mm/state_big.bin")
            self.assertEqual(entry["size_bytes"], len(payload))
            self.assertEqual(entry["sha256"], hashlib.sha256(payload).hexdigest())

            # Render summary chart PNG
            chart_png = out_dir / "summary_chart.png"
            ANALYSE.render_summary_chart(s1, chart_png)
            self.assertTrue(chart_png.exists())
            self.assertGreater(chart_png.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
