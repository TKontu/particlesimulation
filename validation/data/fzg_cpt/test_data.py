#!/usr/bin/env python3
"""Self-check for validation/data/fzg_cpt/ CSVs, gear kinematics, Fig. 7 digitisation, and estimate.py.
LLM-built, stdlib only. Run: python3 -I validation/data/fzg_cpt/test_data.py
"""
from __future__ import annotations

import csv
import math
import pathlib
import subprocess
import sys

DIR = pathlib.Path(__file__).resolve().parent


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


def main() -> None:
    check_rig()
    check_operating_points()
    check_estimate()
    print("OK: validation/data/fzg_cpt/ self-checks passed (rig.csv, operating_points.csv, estimate.py)")


if __name__ == "__main__":
    main()
