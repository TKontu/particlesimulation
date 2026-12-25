#!/usr/bin/env python3
"""Build valid SceneCase JSON files for the TUM FZG C-PT gearbox (Liu et al. 2018, M1-036 / M1-112).

Reads `rig.csv` and `operating_points.csv` (stdlib only) and emits a `SceneCase` JSON with exact
DIN 3960 / ISO 21771 `involute_gear` geometry and meshing `start_angle_rad` alignment.

Profiles:
  default         Decision 0038 promoted 0.226 GPU-h/s default stack (zero flag soup).
  cuda-floor-030  Explicit promoted cuda-floor-030 fields (no retired/collapsed keys).
  legacy          Dec-16 wall-particle scheme (explicit legacy opt-outs).

Examples:
  python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 2.0 --c0-mult 2.5 --out /tmp/fzg_op11_2mm.json
  python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 1.5 --c0-mult 2.5 --out /tmp/fzg_op11_15mm.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import sys
from typing import Any

DIR = pathlib.Path(__file__).resolve().parent
GRAVITY_M_S2 = 9.81
PROFILES = ("default", "cuda-floor-030", "legacy")

# Promoted Decision 0038 / A115-validated cuda-floor-030 fields (no retired/collapsed keys).
# Note: `reorder_every` is intentionally omitted (0) on closed-housing FZG C-PT because
# `cell_order::check` refuses `reorder_every > 0` without a `circulation` particle pool.
CUDA_FLOOR_030_WCSPH: dict[str, Any] = {
    "wall_layers": 3,
    "cfl": 0.41,
    "viscous_cfl": 0.125,
    "guard_interval_steps": 50,
    "hydrostatic_init": True,
    "riemann_dissipation_limiter": True,
    "riemann_dissipation_min_beta": 0.5,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
    "wall_acceleration_pressure": True,
    "precision": "f32",
    "density_diffusion_delta": 0.1,
    "density_rate_from_new_velocity": True,
    "density_reset_interval_steps": 100,
    "density_reset_two_sided": True,
    "density_reset_relaxation": 0.02,
    "particle_shifting": 2.0,
    "shift_interval_steps": 3,
    "shift_wall_tangent_exact_normal": True,
    "tensile_pressure_floor_pa": -100000.0,
    "wall_pressure": "pair",
    "wall_dissipation_normal_only": True,
    "exact_wall_map": True,
    "wall_map_guard": True,
    "wall_map_sparse": True,
    "wall_map_ksum_lattice": True,
    "wall_map_corner_exact_normal": True,
    "wall_map_pinch_relief": True,
}

LEGACY_WCSPH: dict[str, Any] = {
    "h_ratio": 1.5,
    "wall_layers": 3,
    "cfl": 0.25,
    "viscous_cfl": 0.125,
    "guard_interval_steps": 1,
    "hydrostatic_init": True,
    "riemann_dissipation_limiter": True,
    "riemann_dissipation_min_beta": 0.0,
    "riemann_dissipation_gravity_cut": 0.0,
    "riemann_dissipation_froude_scale": 0.0,
    "wall_acceleration_pressure": True,
    "precision": "f32",
    "density_diffusion_delta": 0.0,
    "density_rate_from_new_velocity": False,
    "density_reset_interval_steps": 0,
    "density_reset_two_sided": False,
    "density_reset_relaxation": 1.0,
    "particle_shifting": 0.0,
    "shift_interval_steps": 1,
    "shift_wall_tangent_exact_normal": False,
    "tensile_pressure_floor_pa": None,
    "wall_dissipation_normal_only": False,
    "exact_wall_map": False,
    "wall_map_guard": False,
    "wall_map_sparse": False,
    "wall_map_ksum_lattice": False,
    "wall_map_corner_exact_normal": False,
    "wall_map_pinch_relief": False,
}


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
    profile: str = "default",
    c0_mult: float = 1.0,
    no_wall_suction: bool = False,
    monaghan_central: bool = False,
    pinch_relief: bool = False,
    save_every_s: float | None = None,
    sample_every_steps: int = 200,
) -> dict[str, Any]:
    if not (dp_mm > 0.0 and math.isfinite(dp_mm)):
        raise ValueError(f"dp_mm must be finite and > 0 (got {dp_mm})")
    if not (end_time_s > 0.0 and math.isfinite(end_time_s)):
        raise ValueError(f"end_time_s must be finite and > 0 (got {end_time_s})")
    if not (ramp_s >= 0.0 and math.isfinite(ramp_s)):
        raise ValueError(f"ramp_s must be finite and >= 0 (got {ramp_s})")
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile {profile!r}; expected one of {PROFILES}")
    if not (c0_mult >= 1.0 and math.isfinite(c0_mult)):
        raise ValueError(f"c0_mult must be finite and >= 1.0 (got {c0_mult})")
    if save_every_s is not None and not (save_every_s > 0.0 and math.isfinite(save_every_s)):
        raise ValueError(f"save_every_s must be finite and > 0 when set (got {save_every_s})")
    if not (isinstance(sample_every_steps, int) and sample_every_steps >= 1):
        raise ValueError(f"sample_every_steps must be an int >= 1 (got {sample_every_steps!r})")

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
    sound_speed_m_s = math.ceil(10.0 * c0_mult * u_scale * 100.0) / 100.0

    dp_m = dp_mm * 1e-3
    est_cells = int(math.ceil(2.5 * (lx * ly * lz) / (dp_m ** 3)))
    max_particles = max(1_000_000, est_cells)

    if profile == "default":
        wcsph: dict[str, Any] = {
            "viscosity_pa_s": viscosity_pa_s,
            "gravity_m_s2": GRAVITY_M_S2,
            "damping_time_s": 0.0,
            "end_time_s": end_time_s,
            "max_neighbours": 256,
        }
    elif profile == "cuda-floor-030":
        wcsph = {
            "h_ratio": 1.5,
            "viscosity_pa_s": viscosity_pa_s,
            "gravity_m_s2": GRAVITY_M_S2,
            "damping_time_s": 0.0,
            "end_time_s": end_time_s,
            "max_neighbours": 256,
            **CUDA_FLOOR_030_WCSPH,
        }
    else:
        wcsph = {
            "viscosity_pa_s": viscosity_pa_s,
            "gravity_m_s2": GRAVITY_M_S2,
            "damping_time_s": 0.0,
            "end_time_s": end_time_s,
            "max_neighbours": 256,
            **LEGACY_WCSPH,
        }
    if no_wall_suction:
        wcsph["wall_pressure_non_negative"] = True
    if monaghan_central:
        wcsph["viscosity_form"] = "monaghan_central"
        wcsph["viscous_cfl"] = 0.05
    if pinch_relief:
        wcsph["wall_map_pinch_relief"] = True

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
            "sample_every_steps": sample_every_steps,
            "wcsph": wcsph,
        }
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Build FZG C-PT SceneCase JSON from rig.csv and operating_points.csv.")
    p.add_argument("--op", default="OP-03", help="Operating point ID from operating_points.csv (default: OP-03)")
    p.add_argument("--dp-mm", type=float, default=2.0, help="Particle spacing in mm (default: 2.0)")
    p.add_argument("--end-time-s", type=float, default=1.0, help="Simulation end time in s (default: 1.0)")
    p.add_argument("--ramp-s", type=float, default=0.05, help="Spin-up ramp duration in s (default: 0.05)")
    p.add_argument(
        "--profile",
        choices=PROFILES,
        default="default",
        help="Solver profile: 'default' (Decision 0038 promoted stack, zero flag soup), 'cuda-floor-030', or 'legacy'",
    )
    p.add_argument(
        "--c0-mult",
        type=float,
        default=1.0,
        help="Sound-speed headroom multiplier >= 1.0 applied to 10 * u_scale (default: 1.0)",
    )
    p.add_argument(
        "--no-wall-suction",
        action="store_true",
        help="Enable wall_pressure_non_negative: true (M1-118 wall-suction sensitivity)",
    )
    p.add_argument(
        "--monaghan-central",
        action="store_true",
        help="Set viscosity_form: monaghan_central and viscous_cfl: 0.05 (M1-118 central viscosity sensitivity)",
    )
    p.add_argument(
        "--pinch-relief",
        action="store_true",
        help="Enable wall_map_pinch_relief: true (M1-121 sub-dp multi-body pinch relief)",
    )
    p.add_argument(
        "--save-every-s",
        type=float,
        default=None,
        help="Validated checkpoint interval [s] for particlesimulation --save-every (CLI flag, not emitted into SceneCase JSON)",
    )
    p.add_argument(
        "--sample-every-steps",
        type=int,
        default=200,
        help="History/body_loads sampling interval in steps (default: 200)",
    )
    p.add_argument("--out", type=pathlib.Path, default=None, help="Output JSON path (stdout if omitted)")
    args = p.parse_args()

    case = build_case(
        args.op,
        dp_mm=args.dp_mm,
        end_time_s=args.end_time_s,
        ramp_s=args.ramp_s,
        profile=args.profile,
        c0_mult=args.c0_mult,
        no_wall_suction=args.no_wall_suction,
        monaghan_central=args.monaghan_central,
        pinch_relief=args.pinch_relief,
        save_every_s=args.save_every_s,
        sample_every_steps=args.sample_every_steps,
    )
    text = json.dumps(case, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text, end="")
    if args.save_every_s is not None:
        target = str(args.out) if args.out is not None else "<case.json>"
        print(
            f"note: pass `--save-every {args.save_every_s:g}` to `particlesimulation run {target}` (CLI-only flag)",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
