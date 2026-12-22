#!/usr/bin/env python3
"""Build all 12 Decision 0033 §7 single toothed FZG-wheel SceneCase JSONs (R26/A95).

Exact FZG C-PT spur wheel (WallShape::InvoluteGear) dipping into FVA3 @ 40 C oil
at OP-11 (2734.0 rpm, 494.6 g) and OP-03 (360.0 rpm, 8.58 g), across dp = 2.0 mm
and 1.0 mm, and three film-suction / viscosity regimes:
  1. locked_baseline: SCHEME.json + wall_map_corner_convex_only + M1-115 speed stack
  2. no_wall_suction: locked_baseline + wall_pressure_non_negative = true
  3. monaghan_central: locked_baseline + viscosity_form = monaghan_central, viscous_cfl = 0.05

Zero solver edits. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[4]
SCHEME_PATH = ROOT / "validation" / "runs" / "M1-035" / "SCHEME.json"

# Compact housing & exact FZG C-PT wheel from validation/data/fzg_cpt/rig.csv
HOUSING_SIZE_M = [0.180, 0.160, 0.030]
WHEEL_CENTRE_M = [0.090, 0.080, 0.015]
WHEEL_MODULE_M = 0.0045
WHEEL_TEETH = 24
WHEEL_PRESSURE_ANGLE_DEG = 20.0
WHEEL_PROFILE_SHIFT = 0.171
WHEEL_TIP_DIAMETER_M = 0.1184  # R_a = 59.2 mm
WHEEL_ROOT_DIAMETER_M = 0.09829  # R_f = 49.145 mm
WHEEL_FACE_WIDTH_M = 0.014
WHEEL_TIP_RADIUS_M = 0.5 * WHEEL_TIP_DIAMETER_M  # 0.0592 m
WHEEL_IMMERSION_M = 0.0270  # exact FZG e_2 = 27.0 mm
FILL_HEIGHT_M = round(WHEEL_CENTRE_M[1] - WHEEL_TIP_RADIUS_M + WHEEL_IMMERSION_M, 6)  # 0.0478 m
SHAFT_AXIS_Y_M = WHEEL_CENTRE_M[1]  # 0.080 m

# FVA3 oil @ 40 C
RHO_KG_M3 = 864.0
NU_M2_S = 95.0e-6
MU_PA_S = RHO_KG_M3 * NU_M2_S  # 0.08208 Pa s
GRAVITY_M_S2 = 9.81

OMEGA_OP11_RAD_S = 2.0 * math.pi * 2734.0 / 60.0  # 286.3038 rad/s
OMEGA_OP03_RAD_S = 2.0 * math.pi * 360.0 / 60.0   # 37.6991 rad/s

OPERATING_POINTS: dict[str, dict[str, Any]] = {
    "op11": {
        "name": "toothed_wheel_op11",
        "fzg_label": "OP-11",
        "n2_rpm": 2734.0,
        "omega_rad_s": OMEGA_OP11_RAD_S,
        "v_tip_m_s": OMEGA_OP11_RAD_S * WHEEL_TIP_RADIUS_M,  # 16.949 m/s
        "accel_g": (OMEGA_OP11_RAD_S ** 2 * WHEEL_TIP_RADIUS_M) / GRAVITY_M_S2,  # 494.64 g
        "c0_m_s": 170.0,
        "end_time_s": 0.050,
        "ramp_s": 0.010,
        "average_from_s": 0.030,
        "save_every_s": 0.002,
        "sample_every_steps": {2.0: 50, 1.0: 100},
    },
    "op03": {
        "name": "toothed_wheel_op03",
        "fzg_label": "OP-03",
        "n2_rpm": 360.0,
        "omega_rad_s": OMEGA_OP03_RAD_S,
        "v_tip_m_s": OMEGA_OP03_RAD_S * WHEEL_TIP_RADIUS_M,  # 2.232 m/s
        "accel_g": (OMEGA_OP03_RAD_S ** 2 * WHEEL_TIP_RADIUS_M) / GRAVITY_M_S2,  # 8.58 g
        "c0_m_s": 23.0,
        "end_time_s": 0.200,
        "ramp_s": 0.025,
        "average_from_s": 0.120,
        "save_every_s": 0.008,
        "sample_every_steps": {2.0: 40, 1.0: 80},
    },
}

SPACINGS_MM: tuple[float, ...] = (2.0, 1.0)
VARIANTS: tuple[str, ...] = ("locked_baseline", "no_wall_suction", "monaghan_central")


def wheel_shape_dict() -> dict[str, Any]:
    return {
        "involute_gear": {
            "centre_m": list(WHEEL_CENTRE_M),
            "module_m": WHEEL_MODULE_M,
            "teeth": WHEEL_TEETH,
            "pressure_angle_deg": WHEEL_PRESSURE_ANGLE_DEG,
            "profile_shift": WHEEL_PROFILE_SHIFT,
            "tip_diameter_m": WHEEL_TIP_DIAMETER_M,
            "root_diameter_m": WHEEL_ROOT_DIAMETER_M,
            "face_width_m": WHEEL_FACE_WIDTH_M,
        }
    }


def case_id(op: str, dp_mm: float, variant: str) -> str:
    dp_tag = f"{int(round(dp_mm))}mm"
    return f"toothed_wheel_{op}_{dp_tag}_{variant}"


def load_scheme() -> dict[str, Any]:
    return json.loads(SCHEME_PATH.read_text(encoding="utf-8"))


def build_case(op: str, dp_mm: float, variant: str) -> dict[str, Any]:
    if op not in OPERATING_POINTS:
        raise ValueError(f"Unknown operating point: {op!r}")
    if dp_mm not in SPACINGS_MM:
        raise ValueError(f"Unsupported spacing: {dp_mm!r}")
    if variant not in VARIANTS:
        raise ValueError(f"Unknown variant: {variant!r}")

    cfg = OPERATING_POINTS[op]
    dp_m = dp_mm * 1e-3
    scheme = load_scheme()

    wcsph: dict[str, Any] = {
        "h_ratio": 1.5,
        "viscosity_pa_s": MU_PA_S,
        "gravity_m_s2": GRAVITY_M_S2,
        "wall_layers": 3,
        "cfl": 0.25,
        "viscous_cfl": 0.125,
        "damping_time_s": 0.0,
        "end_time_s": cfg["end_time_s"],
        "max_neighbours": 256,
        "hydrostatic_init": True,
        "wall_acceleration_pressure": True,
        "speed_guard_fraction": 0.2,
        "guard_interval_steps": 10,
    }
    # Overlay locked SCHEME.json
    wcsph.update(scheme)
    # Apply M1-118 convex corner fix + M1-115 speed stack (f32 wall maps shared by all variants)
    wcsph["wall_map_corner_convex_only"] = True
    wcsph["wall_map_reach_test"] = True
    wcsph["shift_single_precision"] = True
    wcsph["listless_float4"] = True
    wcsph["wall_map_half"] = False

    if variant == "locked_baseline":
        wcsph["wall_pressure_non_negative"] = False
        wcsph["viscosity_form"] = "morris"
    elif variant == "no_wall_suction":
        wcsph["wall_pressure_non_negative"] = True
        wcsph["viscosity_form"] = "morris"
    elif variant == "monaghan_central":
        wcsph["wall_pressure_non_negative"] = False
        wcsph["viscosity_form"] = "monaghan_central"
        wcsph["viscous_cfl"] = 0.05

    est_n = int(math.ceil(2.0 * (HOUSING_SIZE_M[0] * HOUSING_SIZE_M[1] * HOUSING_SIZE_M[2]) / (dp_m ** 3)))
    max_particles = max(500_000, est_n)

    return {
        "scene": {
            "housing": {"size_m": list(HOUSING_SIZE_M)},
            "bodies": [
                {
                    "label": "wheel",
                    "shape": wheel_shape_dict(),
                    "start_angle_rad": 0.0,
                    "omega_rad_s": cfg["omega_rad_s"],
                    "ramp_s": cfg["ramp_s"],
                }
            ],
            "fill_height_m": FILL_HEIGHT_M,
            "spacing_m": dp_m,
            "density_kg_m3": RHO_KG_M3,
            "sound_speed_m_s": cfg["c0_m_s"],
            "clearance_spacings": 0.5,
            "max_particles": max_particles,
            "sample_every_steps": cfg["sample_every_steps"][dp_mm],
            "wcsph": wcsph,
        }
    }


def build_all(out_dir: pathlib.Path) -> list[dict[str, Any]]:
    cases_dir = out_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, Any]] = []
    for dp_mm in SPACINGS_MM:
        stage = 2 if dp_mm == 2.0 else 3
        for op in ("op11", "op03"):
            cfg = OPERATING_POINTS[op]
            for variant in VARIANTS:
                cid = case_id(op, dp_mm, variant)
                case_obj = build_case(op, dp_mm, variant)
                path = cases_dir / f"{cid}.json"
                path.write_text(json.dumps(case_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                manifest.append(
                    {
                        "id": cid,
                        "stage": stage,
                        "op": op,
                        "fzg_label": cfg["fzg_label"],
                        "dp_mm": dp_mm,
                        "variant": variant,
                        "n2_rpm": cfg["n2_rpm"],
                        "omega_rad_s": cfg["omega_rad_s"],
                        "v_tip_m_s": round(cfg["v_tip_m_s"], 6),
                        "accel_g": round(cfg["accel_g"], 3),
                        "c0_m_s": cfg["c0_m_s"],
                        "end_time_s": cfg["end_time_s"],
                        "ramp_s": cfg["ramp_s"],
                        "average_from_s": cfg["average_from_s"],
                        "save_every_s": cfg["save_every_s"],
                        "shaft_axis_y_m": SHAFT_AXIS_Y_M,
                        "case_path": str(path),
                    }
                )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description="Build Decision 0033 §7 single toothed-wheel SceneCase JSONs.")
    ap.add_argument("out_dir", type=pathlib.Path, help="Output directory for cases/ and manifest.json")
    args = ap.parse_args()
    manifest = build_all(args.out_dir.resolve())
    print(f"Wrote {len(manifest)} toothed-wheel SceneCase JSONs to {args.out_dir / 'cases'}")


if __name__ == "__main__":
    main()
