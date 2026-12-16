#!/usr/bin/env python3
"""Build valid SceneCase JSON files for the TUM FZG C-PT gearbox (Liu et al. 2018, M1-036 / M1-112).

Reads `rig.csv` and `operating_points.csv` (stdlib only) and emits a `SceneCase` JSON with exact
DIN 3960 / ISO 21771 `involute_gear` geometry and meshing `start_angle_rad` alignment.

Examples:
  python3 -I validation/data/fzg_cpt/build_case.py --op OP-03 --dp-mm 2.0 --out /tmp/fzg_op03_2mm.json
  python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 1.5 --out /tmp/fzg_op11_15mm.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
from typing import Any

DIR = pathlib.Path(__file__).resolve().parent
GRAVITY_M_S2 = 9.81


def load_rig() -> dict[str, dict[str, str]]:
    with (DIR / "rig.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return {r["symbol"]: r for r in rows}


def load_operating_points() -> dict[str, dict[str, str]]:
    with (DIR / "operating_points.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return {r["id"]: r for r in rows}


def meshing_wheel_start_angle_rad(z_wheel: int) -> float:
    """Start angle [rad] for the right-hand wheel so a tooth space faces -x (pinion tooth 0 at +x)."""
    pitch = 2.0 * math.pi / float(z_wheel)
    return (math.pi - 0.5 * pitch) % pitch


def build_case(
    op_id: str,
    *,
    dp_mm: float = 2.0,
    end_time_s: float = 1.0,
    ramp_s: float = 0.05,
) -> dict[str, Any]:
    if not (dp_mm > 0.0 and math.isfinite(dp_mm)):
        raise ValueError(f"dp_mm must be finite and > 0 (got {dp_mm})")
    if not (end_time_s > 0.0 and math.isfinite(end_time_s)):
        raise ValueError(f"end_time_s must be finite and > 0 (got {end_time_s})")
    if not (ramp_s >= 0.0 and math.isfinite(ramp_s)):
        raise ValueError(f"ramp_s must be finite and >= 0 (got {ramp_s})")

    rig = load_rig()
    ops = load_operating_points()
    if op_id not in ops:
        raise ValueError(f"Unknown operating point {op_id!r}; expected one of {sorted(ops)}")
    op = ops[op_id]

    mm = lambda sym: float(rig[sym]["value"]) * 1e-3
    a_m = mm("a")
    z1 = int(float(rig["z_1"]["value"]))
    z2 = int(float(rig["z_2"]["value"]))
    m_n = mm("m_n")
    alpha_n_deg = float(rig["alpha_n"]["value"])
    x1 = float(rig["x_1"]["value"])
    x2 = float(rig["x_2"]["value"])
    b1 = mm("b_1")
    b2 = mm("b_2")
    da1 = mm("d_a1")
    da2 = mm("d_a2")
    df1 = mm("d_f1")
    df2 = mm("d_f2")

    lx = mm("L_h")
    ly = mm("H_h")
    lz = mm("W_h")
    y_axis = mm("y_axis")
    z_oil_rel = mm("z_oil_rel")
    h_oil = y_axis - z_oil_rel

    # Horizontal centreing of the gear pair inside the housing; axial centreing at lz/2.
    x1_c = 0.5 * lx - 0.5 * a_m
    x2_c = 0.5 * lx + 0.5 * a_m
    z_c = 0.5 * lz

    oil_key = op["oil"].strip().lower()
    rho = float(rig[f"rho_{oil_key}_15"]["value"])
    nu_m2_s = float(rig[f"nu_{oil_key}_40"]["value"]) * 1e-6
    viscosity_pa_s = rho * nu_m2_s

    # Liu et al. 2018 Sec. 2.4: pinion CCW (+z), wheel CW (-z) in front view.
    n1_rpm = float(op["n1_rpm"])
    omega1 = 2.0 * math.pi * n1_rpm / 60.0
    omega2 = -omega1 * (float(z1) / float(z2))

    ra1 = 0.5 * da1
    ra2 = 0.5 * da2
    u_scale = max(abs(omega1) * ra1, abs(omega2) * ra2, math.sqrt(2.0 * GRAVITY_M_S2 * h_oil))
    sound_speed_m_s = math.ceil(10.0 * u_scale * 100.0) / 100.0

    dp_m = dp_mm * 1e-3
    est_cells = int(math.ceil(2.5 * (lx * ly * lz) / (dp_m ** 3)))
    max_particles = max(1_000_000, est_cells)

    return {
        "scene": {
            "housing": {"size_m": [lx, ly, lz]},
            "bodies": [
                {
                    "label": "pinion",
                    "shape": {
                        "involute_gear": {
                            "centre_m": [x1_c, y_axis, z_c],
                            "module_m": m_n,
                            "teeth": z1,
                            "pressure_angle_deg": alpha_n_deg,
                            "profile_shift": x1,
                            "tip_diameter_m": da1,
                            "root_diameter_m": df1,
                            "face_width_m": b1,
                        }
                    },
                    "start_angle_rad": 0.0,
                    "omega_rad_s": omega1,
                    "ramp_s": ramp_s,
                },
                {
                    "label": "wheel",
                    "shape": {
                        "involute_gear": {
                            "centre_m": [x2_c, y_axis, z_c],
                            "module_m": m_n,
                            "teeth": z2,
                            "pressure_angle_deg": alpha_n_deg,
                            "profile_shift": x2,
                            "tip_diameter_m": da2,
                            "root_diameter_m": df2,
                            "face_width_m": b2,
                        }
                    },
                    "start_angle_rad": meshing_wheel_start_angle_rad(z2),
                    "omega_rad_s": omega2,
                    "ramp_s": ramp_s,
                },
            ],
            "fill_height_m": h_oil,
            "spacing_m": dp_m,
            "density_kg_m3": rho,
            "sound_speed_m_s": sound_speed_m_s,
            "clearance_spacings": 0.5,
            "max_particles": max_particles,
            "sample_every_steps": 200,
            "wcsph": {
                "h_ratio": 1.5,
                "viscosity_pa_s": viscosity_pa_s,
                "gravity_m_s2": GRAVITY_M_S2,
                "wall_layers": 3,
                "cfl": 0.25,
                "viscous_cfl": 0.125,
                "damping_time_s": 0.0,
                "end_time_s": end_time_s,
                "max_neighbours": 256,
                "hydrostatic_init": True,
                "riemann_dissipation_limiter": True,
                "wall_acceleration_pressure": True,
                "precision": "f32",
            },
        }
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Build FZG C-PT SceneCase JSON from rig.csv and operating_points.csv.")
    p.add_argument("--op", default="OP-03", help="Operating point ID from operating_points.csv (default: OP-03)")
    p.add_argument("--dp-mm", type=float, default=2.0, help="Particle spacing in mm (default: 2.0)")
    p.add_argument("--end-time-s", type=float, default=1.0, help="Simulation end time in s (default: 1.0)")
    p.add_argument("--ramp-s", type=float, default=0.05, help="Spin-up ramp duration in s (default: 0.05)")
    p.add_argument("--out", type=pathlib.Path, default=None, help="Output JSON path (stdout if omitted)")
    args = p.parse_args()

    case = build_case(args.op, dp_mm=args.dp_mm, end_time_s=args.end_time_s, ramp_s=args.ramp_s)
    text = json.dumps(case, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
