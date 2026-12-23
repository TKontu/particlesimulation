#!/usr/bin/env python3
"""Self-check for validation/data/fzg_cpt/ CSVs, gear kinematics, Fig. 7 digitisation, build_case.py, and estimate.py.
LLM-built, stdlib only. Run: python3 -I validation/data/fzg_cpt/test_data.py
"""
from __future__ import annotations

import csv
import importlib.util
import json
import math
import pathlib
import subprocess
import sys
import tempfile

DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = DIR.parents[2]


def load_csv(name: str) -> list[dict[str, str]]:
    with (DIR / name).open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows, f"{name} is empty"
    return rows


def check_rig() -> None:
    rows = load_csv("rig.csv")
    expected_cols = ["symbol", "parameter", "value", "unit", "source", "location", "basis", "notes"]
    assert list(rows[0].keys()) == expected_cols, f"unexpected rig.csv columns: {list(rows[0].keys())}"
    by_sym = {r["symbol"]: r for r in rows}
    assert len(by_sym) == len(rows), "duplicate symbol in rig.csv"
    for r in rows:
        for col in ("symbol", "parameter", "value", "unit", "source", "basis"):
            assert r[col].strip(), f"empty {col} in rig.csv row {r['symbol']}"

    # Involute profile-shift self-consistency: a = 91.5 mm, z1=16, z2=24, mn=4.5, alpha=20 deg
    a = float(by_sym["a"]["value"])
    z1 = float(by_sym["z_1"]["value"])
    z2 = float(by_sym["z_2"]["value"])
    mn = float(by_sym["m_n"]["value"])
    alpha = math.radians(float(by_sym["alpha_n"]["value"]))
    x1 = float(by_sym["x_1"]["value"])
    x2 = float(by_sym["x_2"]["value"])
    a0 = mn * (z1 + z2) / 2.0
    alpha_w = math.acos((a0 / a) * math.cos(alpha))
    inv = lambda ang: math.tan(ang) - ang
    x_sum_expected = (z1 + z2) * (inv(alpha_w) - inv(alpha)) / (2.0 * math.tan(alpha))
    assert abs((x1 + x2) - x_sum_expected) < 1e-3, f"x1+x2={x1+x2} vs expected {x_sum_expected:.4f}"

    # Operating pitch diameters and immersion depths
    dw1 = 2.0 * a * z1 / (z1 + z2)
    dw2 = 2.0 * a * z2 / (z1 + z2)
    assert abs(dw1 - float(by_sym["d_w1"]["value"])) < 1e-6
    assert abs(dw2 - float(by_sym["d_w2"]["value"])) < 1e-6
    ra1 = float(by_sym["d_a1"]["value"]) / 2.0
    ra2 = float(by_sym["d_a2"]["value"]) / 2.0
    z_oil = float(by_sym["z_oil_rel"]["value"])
    assert abs((ra1 - z_oil) - float(by_sym["e_1"]["value"])) < 0.1
    assert abs((ra2 - z_oil) - float(by_sym["e_2"]["value"])) < 0.1


def check_operating_points() -> None:
    rows = load_csv("operating_points.csv")
    assert len(rows) == 12, f"expected 12 operating points, got {len(rows)}"
    dw1 = 0.0732
    da1 = 0.0825
    loss_rows = []
    for r in rows:
        n1 = float(r["n1_rpm"])
        n2 = float(r["n2_rpm"])
        vt = float(r["vt_m_s"])
        vtip1 = float(r["vtip1_m_s"])
        assert abs(n2 - n1 * 16.0 / 24.0) < 0.1, f"n2 mismatch in {r['id']}"
        assert abs(math.pi * dw1 * n1 / 60.0 - vt) < 0.05, f"vt mismatch in {r['id']}"
        assert abs(math.pi * da1 * n1 / 60.0 - vtip1) < 0.002, f"vtip1 mismatch in {r['id']}"
        if r["quantity"] == "churning_power_loss":
            loss_rows.append(r)
            p_m = float(r["measured_W"])
            sd_m = float(r["measured_sd_W"])
            t1 = float(r["pinion_equiv_torque_Nm"])
            t1_sd = float(r["pinion_equiv_torque_sd_Nm"])
            omega1 = 2.0 * math.pi * n1 / 60.0
            assert abs(t1 - p_m / omega1) < 0.001
            assert abs(t1_sd - sd_m / omega1) < 0.001
            # Paper Sec. 4.2 states pinion CFD shares 13-23% of total CFD churning loss
            share = float(r["cfd_pinion_W"]) / float(r["cfd_total_W"])
            assert 0.125 <= share <= 0.24, f"pinion CFD share {share:.3f} outside 13-23% in {r['id']}"
    assert len(loss_rows) == 3


def check_estimate() -> None:
    res = subprocess.run([sys.executable, "-I", str(DIR / "estimate.py")], capture_output=True, text=True, check=True)
    out = res.stdout
    assert "EXCEEDS" in out and "OK" in out, "expected 1G/4G cap status in estimate.py output"
    assert "cuda-floor-030" in out, "expected cuda-floor-030 throughput in estimate.py output"
    assert "A2000_h_legacy" in out and "A2000_h_cf030" in out, "expected both legacy and cf030 columns in estimate.py"
    assert "tot_f16_GB" in out, "expected wall_map_half f16 VRAM column in estimate.py"
    assert "Decision 0033 Sec. 3 weekend study total" in out, "expected weekend study budget summary in estimate.py"
    assert "LLM-built, NOT a measurement" in out, "expected explicit LLM-built estimate basis label"
    assert "OP-12" in out, "expected OP-12 in estimate.py operating-point tables"


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, f"cannot load {path}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_build_case() -> None:
    bc = _load_module("fzg_cpt_build_case", DIR / "build_case.py")
    for op_id in ("OP-03", "OP-10", "OP-11"):
        with tempfile.TemporaryDirectory() as td:
            out_path = pathlib.Path(td) / f"{op_id.lower()}.json"
            subprocess.run(
                [sys.executable, "-I", str(DIR / "build_case.py"), "--op", op_id, "--dp-mm", "2.0", "--out", str(out_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(out_path.read_text(encoding="utf-8"))
        assert "scene" in data, f"missing scene block for {op_id}"
        sc = data["scene"]
        assert sc["housing"]["size_m"] == [0.260, 0.171, 0.056]
        assert abs(sc["fill_height_m"] - 0.0533) < 1e-9
        assert abs(sc["spacing_m"] - 0.002) < 1e-12
        assert abs(sc["density_kg_m3"] - 864.0) < 1e-9
        assert sc["wcsph"]["cfl"] == 0.25
        assert sc["wcsph"]["wall_layers"] == 3
        assert "exact_wall_map" not in sc["wcsph"], "default legacy profile must stay backwards-compatible"
        assert len(sc["bodies"]) == 2
        pin, whl = sc["bodies"]
        assert pin["label"] == "pinion" and whl["label"] == "wheel"
        pg = pin["shape"]["involute_gear"]
        wg = whl["shape"]["involute_gear"]
        assert pg["teeth"] == 16 and wg["teeth"] == 24
        # Centre distance a = 91.5 mm
        dx = wg["centre_m"][0] - pg["centre_m"][0]
        assert abs(dx - 0.0915) < 1e-12
        # Counter-rotating with exact gear ratio
        w1, w2 = pin["omega_rad_s"], whl["omega_rad_s"]
        assert w1 > 0.0 and w2 < 0.0
        assert abs(16 * w1 + 24 * w2) / (16 * abs(w1) + 24 * abs(w2)) < 1e-12
        assert abs(pin["start_angle_rad"] - 0.0) < 1e-12
        assert abs(whl["start_angle_rad"] - math.pi / 24.0) < 1e-12
        # Sound speed satisfies c0 >= 10 * speed_scale
        u_scale = max(abs(w1) * 0.5 * pg["tip_diameter_m"], abs(w2) * 0.5 * wg["tip_diameter_m"], math.sqrt(2.0 * 9.81 * sc["fill_height_m"]))
        assert sc["sound_speed_m_s"] >= 10.0 * u_scale
    # Direct API check at 1.5 mm
    c15 = bc.build_case("OP-03", dp_mm=1.5)
    assert abs(c15["scene"]["spacing_m"] - 0.0015) < 1e-12


def check_cuda_floor_profile_and_flags() -> None:
    bc = _load_module("fzg_cpt_build_case", DIR / "build_case.py")
    # Default profile must equal explicit profile="legacy"
    assert bc.build_case("OP-11", dp_mm=1.5) == bc.build_case("OP-11", dp_mm=1.5, profile="legacy")

    # CLI check for --profile cuda-floor-030 + --sample-every-steps + --save-every-s
    with tempfile.TemporaryDirectory() as td:
        out_path = pathlib.Path(td) / "op11_cf030.json"
        res = subprocess.run(
            [
                sys.executable,
                "-I",
                str(DIR / "build_case.py"),
                "--op",
                "OP-11",
                "--dp-mm",
                "1.5",
                "--end-time-s",
                "0.5",
                "--profile",
                "cuda-floor-030",
                "--sample-every-steps",
                "100",
                "--save-every-s",
                "0.05",
                "--out",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "--save-every 0.05" in res.stderr, "expected CLI hint for --save-every-s on stderr"
        data = json.loads(out_path.read_text(encoding="utf-8"))
    sc = data["scene"]
    assert sc["sample_every_steps"] == 100
    assert "save_every_s" not in sc, "save_every_s is CLI-only and must not pollute SceneCase JSON"
    w = sc["wcsph"]
    expected_true = (
        "exact_wall_map",
        "wall_map_guard",
        "wall_map_ksum_lattice",
        "wall_map_corner_exact_normal",
        "wall_map_corner_convex_only",
        "density_reset_two_sided",
        "density_rate_from_new_velocity",
        "shift_wall_tangent_exact_normal",
        "wall_map_reach_test",
        "wall_map_half",
        "shift_single_precision",
        "listless_float4",
        "wall_map_fast_f32",
        "listless_slim_f32",
        "riemann_dissipation_limiter",
        "wall_dissipation_normal_only",
    )
    for key in expected_true:
        assert w[key] is True, f"expected {key}=True in cuda-floor-030"
    assert w["cfl"] == 0.41
    assert w["viscous_cfl"] == 0.125
    assert w["shift_interval_steps"] == 3
    assert w["density_reset_interval_steps"] == 100
    assert abs(w["density_reset_relaxation"] - 0.02) < 1e-12
    assert w["particle_shifting"] == 2.0
    assert w["riemann_dissipation_min_beta"] == 0.5
    assert w["riemann_dissipation_gravity_cut"] == 0.018
    assert w["riemann_dissipation_froude_scale"] == 40.0
    assert w["wall_layers"] == 3
    assert "reorder_every" not in w, "closed-housing FZG case must not set reorder_every"
    assert w.get("wall_pressure_non_negative") is None
    assert w.get("viscosity_form") is None
    assert "wall_map_pinch_relief" not in w, "pinch_relief must remain omitted by default"

    # Opt-in --pinch-relief flag (M1-121)
    c_pr = bc.build_case("OP-11", dp_mm=2.0, profile="cuda-floor-030", pinch_relief=True)
    assert c_pr["scene"]["wcsph"]["wall_map_pinch_relief"] is True
    c_nopr = bc.build_case("OP-11", dp_mm=2.0, profile="cuda-floor-030")
    assert "wall_map_pinch_relief" not in c_nopr["scene"]["wcsph"]
    with tempfile.TemporaryDirectory() as td:
        p_pr = pathlib.Path(td) / "pr.json"
        subprocess.run(
            [
                sys.executable, "-I", str(DIR / "build_case.py"),
                "--op", "OP-11", "--dp-mm", "2.0", "--profile", "cuda-floor-030",
                "--pinch-relief", "--out", str(p_pr),
            ],
            capture_output=True, text=True, check=True,
        )
        d_pr = json.loads(p_pr.read_text(encoding="utf-8"))["scene"]["wcsph"]
    assert d_pr["wall_map_pinch_relief"] is True

    # Sensitivity flags: --no-wall-suction and --monaghan-central
    with tempfile.TemporaryDirectory() as td:
        p_nosuc = pathlib.Path(td) / "nosuc.json"
        p_mc = pathlib.Path(td) / "mc.json"
        subprocess.run(
            [
                sys.executable, "-I", str(DIR / "build_case.py"),
                "--op", "OP-11", "--dp-mm", "1.5", "--profile", "cuda-floor-030",
                "--no-wall-suction", "--out", str(p_nosuc),
            ],
            capture_output=True, text=True, check=True,
        )
        subprocess.run(
            [
                sys.executable, "-I", str(DIR / "build_case.py"),
                "--op", "OP-11", "--dp-mm", "1.5", "--profile", "cuda-floor-030",
                "--monaghan-central", "--out", str(p_mc),
            ],
            capture_output=True, text=True, check=True,
        )
        d_nosuc = json.loads(p_nosuc.read_text(encoding="utf-8"))["scene"]["wcsph"]
        d_mc = json.loads(p_mc.read_text(encoding="utf-8"))["scene"]["wcsph"]
    assert d_nosuc["wall_pressure_non_negative"] is True
    assert d_mc["viscosity_form"] == "monaghan_central"
    assert d_mc["viscous_cfl"] == 0.05


def check_render_gear_outlines() -> None:
    bc = _load_module("fzg_cpt_build_case", DIR / "build_case.py")
    r2d = _load_module("render_2d_slices", REPO_ROOT / "scripts" / "render_2d_slices.py")
    import matplotlib.pyplot as plt
    from matplotlib.path import Path as MplPath

    fzg = bc.build_case("OP-03", dp_mm=2.0)["scene"]
    pin, whl = fzg["bodies"]
    v1, _, _, _ = r2d.gear_polygon_xy_mm(pin["shape"], r2d.body_angle_rad(pin, 0.0))
    v2, _, _, _ = r2d.gear_polygon_xy_mm(whl["shape"], r2d.body_angle_rad(whl, 0.0))
    assert len(v1) > 100 and len(v2) > 100
    # Verify meshing involute gear polygons do not overlap at t = 0 or after rotation
    for t_s in (0.0, 0.01, 0.05, 0.123):
        p1, _, _, _ = r2d.gear_polygon_xy_mm(pin["shape"], r2d.body_angle_rad(pin, t_s))
        p2, _, _, _ = r2d.gear_polygon_xy_mm(whl["shape"], r2d.body_angle_rad(whl, t_s))
        assert not MplPath(p1).contains_points(p2).any(), f"wheel vertices inside pinion at t={t_s}"
        assert not MplPath(p2).contains_points(p1).any(), f"pinion vertices inside wheel at t={t_s}"

    # Also verify straight-tooth "gear" shape works in draw_geometry_xy and draw_geometry_xz
    straight_case = json.loads((REPO_ROOT / "cases" / "two_body" / "two_gears.json").read_text(encoding="utf-8"))["scene"]

    with tempfile.TemporaryDirectory() as td:
        out_png = pathlib.Path(td) / "fzg_cpt_slices.png"
        fig, axes = plt.subplots(1, 3, figsize=(12.0, 4.0))
        r2d.draw_geometry_xy(axes[0], fzg, t_s=0.05)
        r2d.draw_geometry_xz(axes[1], fzg, y_slice_mm=53.3)
        r2d.draw_geometry_xy(axes[2], straight_case, t_s=0.02)
        fig.savefig(out_png, dpi=100)
        plt.close(fig)
        assert out_png.exists() and out_png.stat().st_size > 2000, "rendered gear slice PNG is empty"


def check_c0_mult_flag() -> None:
    bc = _load_module("fzg_cpt_build_case", DIR / "build_case.py")
    # Default c0_mult=1.0 must match omitted c0_mult identically
    base = bc.build_case("OP-03", dp_mm=2.0, profile="cuda-floor-030")
    explicit = bc.build_case("OP-03", dp_mm=2.0, profile="cuda-floor-030", c0_mult=1.0)
    assert base == explicit, "default c0_mult=1.0 must be 100% identical to omitted c0_mult"
    assert abs(base["scene"]["sound_speed_m_s"] - 23.33) < 1e-12

    # API + CLI check for --c0-mult 2.5
    scaled = bc.build_case("OP-03", dp_mm=2.0, profile="cuda-floor-030", c0_mult=2.5)
    pin = base["scene"]["bodies"][0]
    whl = base["scene"]["bodies"][1]
    u_scale = max(
        abs(pin["omega_rad_s"]) * 0.5 * pin["shape"]["involute_gear"]["tip_diameter_m"],
        abs(whl["omega_rad_s"]) * 0.5 * whl["shape"]["involute_gear"]["tip_diameter_m"],
        math.sqrt(2.0 * 9.81 * base["scene"]["fill_height_m"]),
    )
    expected_scaled = math.ceil(10.0 * 2.5 * u_scale * 100.0) / 100.0
    assert abs(scaled["scene"]["sound_speed_m_s"] - expected_scaled) < 1e-12
    assert abs(expected_scaled - 58.32) < 1e-12
    # All other fields must be unchanged
    scaled_copy = json.loads(json.dumps(scaled))
    scaled_copy["scene"]["sound_speed_m_s"] = base["scene"]["sound_speed_m_s"]
    assert scaled_copy == base, "c0_mult must only change sound_speed_m_s"

    with tempfile.TemporaryDirectory() as td:
        out_path = pathlib.Path(td) / "op03_c0_25.json"
        subprocess.run(
            [
                sys.executable,
                "-I",
                str(DIR / "build_case.py"),
                "--op",
                "OP-03",
                "--dp-mm",
                "2.0",
                "--profile",
                "cuda-floor-030",
                "--c0-mult",
                "2.5",
                "--out",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        cli_data = json.loads(out_path.read_text(encoding="utf-8"))
    assert cli_data == scaled

    # Validation error for c0_mult < 1.0 or non-finite
    for bad in (0.99, 0.0, -2.0, float("nan"), float("inf")):
        try:
            bc.build_case("OP-03", dp_mm=2.0, c0_mult=bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for c0_mult={bad!r}")

    bad_cli = subprocess.run(
        [sys.executable, "-I", str(DIR / "build_case.py"), "--op", "OP-03", "--c0-mult", "0.5"],
        capture_output=True,
        text=True,
    )
    assert bad_cli.returncode != 0, "CLI must reject --c0-mult < 1.0"


def main() -> None:
    check_rig()
    check_operating_points()
    check_estimate()
    check_build_case()
    check_cuda_floor_profile_and_flags()
    check_c0_mult_flag()
    check_render_gear_outlines()
    print(
        "OK: validation/data/fzg_cpt/ self-checks passed "
        "(rig.csv, operating_points.csv, estimate.py, build_case.py [legacy + cuda-floor-030 + flags + c0_mult], render_2d_slices.py)"
    )


if __name__ == "__main__":
    main()
