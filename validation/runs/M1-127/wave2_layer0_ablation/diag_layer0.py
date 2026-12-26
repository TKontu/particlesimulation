#!/usr/bin/env python3
"""M1-127 Wave 2B PSSTATE near-wall Layer-0 diagnostic (0 < d < 3 dp).

LLM-built (R26/A147), not expert-reviewed. Offline CPU-only analysis (stdlib + numpy).
Quantifies fill_0 / fill_1 / fill_2, tangential / radial / wall-normal velocity profiles
(u_theta / v_disk, u_r, u_n), and density / pressure distributions (rho / rho0, p_kPa)
across 0.5-dp bins in 0 < d < 3 dp for `diag_shear_bl` and `diag_wheel_only` PSSTATE files.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import pathlib
import sys
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ANALYSE_WAVES_PATH = HERE.parent / "analyse_waves.py"

_AW_MOD: Any = None


def _aw() -> Any:
    global _AW_MOD
    if _AW_MOD is None:
        spec = importlib.util.spec_from_file_location("m1_127_analyse_waves", ANALYSE_WAVES_PATH)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load {ANALYSE_WAVES_PATH}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _AW_MOD = mod
    return _AW_MOD


def _submerged_annulus_area(r_lo: float, r_hi: float, cy: float, h_oil: float, n_r: int = 512) -> float:
    rs = np.linspace(r_lo, r_hi, n_r, endpoint=False) + 0.5 * (r_hi - r_lo) / n_r
    dr = (r_hi - r_lo) / n_r
    cos_a = np.clip((cy - h_oil) / np.maximum(rs, 1e-12), -1.0, 1.0)
    alpha = np.arccos(cos_a)
    return float(np.sum(2.0 * alpha * rs) * dr)


def analyse_near_wall_layers(fluid: np.ndarray, case: dict[str, Any], *, body_kind: str = "disk") -> dict[str, Any]:
    """Compute 0 < d < 3 dp near-wall layer profiles for disk or wheel side-faces."""
    scene = case["scene"] if "scene" in case and "bodies" in case["scene"] else case
    dp = float(scene["spacing_m"])
    rho0 = float(scene["density_kg_m3"])
    c0 = float(scene["sound_speed_m_s"])
    h_oil = float(scene["fill_height_m"])

    if body_kind == "disk":
        body = next(b for b in scene["bodies"] if "cylinder" in b["shape"])
        cyl = body["shape"]["cylinder"]
        cx, cy, cz = [float(v) for v in cyl["centre_m"]]
        R = float(cyl["radius_m"])
        hl = 0.5 * float(cyl["length_m"])
        r_lo, r_hi = 0.5 * R, 0.95 * R
    elif body_kind == "wheel":
        body = next(b for b in scene["bodies"] if b["label"] == "wheel")
        gear = body["shape"]["involute_gear"]
        cx, cy, cz = [float(v) for v in gear["centre_m"]]
        rf = 0.5 * float(gear["root_diameter_m"])
        hl = 0.5 * float(gear["face_width_m"])
        r_lo, r_hi = 0.4 * rf, 0.95 * rf
    else:
        raise ValueError(f"Unsupported body_kind={body_kind!r}")

    om = float(body["omega_rad_s"])
    x, y, z = fluid[:, 0], fluid[:, 1], fluid[:, 2]
    vx, vy, vz = fluid[:, 3], fluid[:, 4], fluid[:, 5]
    rho = fluid[:, 6]

    dx = x - cx
    dy = y - cy
    dz = z - cz
    r = np.hypot(dx, dy)
    r_safe = np.maximum(r, 1e-12)

    # Radial unit vector e_r (outward), tangential e_t (along disk rotation), wall-normal e_n (outward from side face)
    erx, ery = dx / r_safe, dy / r_safe
    sgn_om = 1.0 if om >= 0.0 else -1.0
    etx, ety = -sgn_om * ery, sgn_om * erx
    sgn_z = np.where(dz >= 0.0, 1.0, -1.0)

    u_r = vx * erx + vy * ery
    u_th = vx * etx + vy * ety
    u_n = vz * sgn_z  # > 0 means moving AWAY from the wall face
    v_disk = abs(om) * r
    u_ratio = u_th / np.maximum(v_disk, 1e-9)
    p_kpa = (c0 * c0 * (rho - rho0)) * 1e-3

    d_face = np.abs(dz) - hl
    sub_face = (r >= r_lo) & (r <= r_hi) & (y < h_oil) & (d_face >= 0.0)

    a_sub = _submerged_annulus_area(r_lo, r_hi, cy, h_oil)
    n_expected_layer = (2.0 * a_sub * dp) / (dp**3) if dp > 0.0 else 0.0

    def _stats(mask: np.ndarray, expected_n: float) -> dict[str, Any]:
        cnt = int(np.sum(mask))
        if cnt == 0:
            return {
                "n": 0,
                "fill": 0.0,
                "u_theta_over_vdisk": None,
                "u_r_mean_m_s": None,
                "u_n_mean_m_s": None,
                "rho_over_rho0_mean": None,
                "p_kpa_mean": None,
                "p_kpa_p10": None,
                "p_kpa_p50": None,
                "p_kpa_p90": None,
                "frac_p_neg": None,
            }
        pm = p_kpa[mask]
        return {
            "n": cnt,
            "fill": round(cnt / expected_n, 5) if expected_n > 0.0 else 0.0,
            "u_theta_over_vdisk": round(float(np.mean(u_ratio[mask])), 5),
            "u_r_mean_m_s": round(float(np.mean(u_r[mask])), 5),
            "u_n_mean_m_s": round(float(np.mean(u_n[mask])), 5),
            "rho_over_rho0_mean": round(float(np.mean(rho[mask] / rho0)), 6),
            "p_kpa_mean": round(float(np.mean(pm)), 3),
            "p_kpa_p10": round(float(np.percentile(pm, 10)), 3),
            "p_kpa_p50": round(float(np.percentile(pm, 50)), 3),
            "p_kpa_p90": round(float(np.percentile(pm, 90)), 3),
            "frac_p_neg": round(float(np.mean(pm < 0.0)), 4),
        }

    layers = {}
    for k in range(3):
        m = sub_face & (d_face >= k * dp) & (d_face < (k + 1) * dp)
        layers[f"layer_{k}"] = _stats(m, n_expected_layer)

    half_dp_bins = []
    for i in range(6):
        lo, hi = 0.5 * i, 0.5 * (i + 1)
        m = sub_face & (d_face >= lo * dp) & (d_face < hi * dp)
        row = _stats(m, 0.5 * n_expected_layer)
        row["d_dp_lo"] = lo
        row["d_dp_hi"] = hi
        half_dp_bins.append(row)

    return {
        "body_kind": body_kind,
        "dp_mm": round(dp * 1e3, 6),
        "n_fluid": int(len(fluid)),
        "n_expected_per_dp_layer": round(n_expected_layer, 2),
        "layers": layers,
        "half_dp_bins_0_to_3dp": half_dp_bins,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Analyse 0 < d < 3 dp near-wall Layer-0 PSSTATE profiles.")
    ap.add_argument("--psstate", type=pathlib.Path, required=True)
    ap.add_argument("--case", type=pathlib.Path, required=True)
    ap.add_argument("--body-kind", choices=("disk", "wheel"), default="disk")
    ap.add_argument("--out", type=pathlib.Path, default=None)
    args = ap.parse_args(argv)

    _, fluid = _aw().read_psstate(args.psstate)
    case = json.loads(args.case.read_text(encoding="utf-8"))
    res = analyse_near_wall_layers(fluid, case, body_kind=args.body_kind)
    txt = json.dumps(res, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    else:
        sys.stdout.write(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
