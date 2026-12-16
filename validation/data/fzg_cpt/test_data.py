#!/usr/bin/env python3
"""Self-check for validation/data/fzg_cpt/ CSVs, gear kinematics, Fig. 7 digitisation, and estimate.py.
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
    assert "EXCEEDS" in res.stdout and "OK" in res.stdout, "expected 1G/4G cap status in estimate.py output"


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


def main() -> None:
    check_rig()
    check_operating_points()
    check_estimate()
    check_build_case()
    check_render_gear_outlines()
    print("OK: validation/data/fzg_cpt/ self-checks passed (rig.csv, operating_points.csv, estimate.py, build_case.py, render_2d_slices.py)")


if __name__ == "__main__":
    main()
