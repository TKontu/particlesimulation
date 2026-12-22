#!/usr/bin/env python3
"""Build all 12 Decision 0033 §7 small fast-wheel SceneCase JSONs (R26/A94).

Smooth-cylinder sump-dipping cases at FZG OP-11 (624.4 g) and OP-03 (11.0 g),
across dp = 2.0 mm and 1.0 mm, and three film-suction / viscosity regimes:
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

# Geometry & FVA3 @ 40 C oil properties (PR #340 film_second_cause/NOTES.md Part A3)
HOUSING_SIZE_M = [0.160, 0.140, 0.030]
WHEEL_CENTRE_M = [0.080, 0.070, 0.015]
WHEEL_RADIUS_M = 0.050
WHEEL_LENGTH_M = 0.014
FILL_HEIGHT_M = 0.035  # wheel bottom y = 0.020 m, immersion e = 0.015 m
SHAFT_AXIS_Y_M = WHEEL_CENTRE_M[1]

RHO_KG_M3 = 864.0
NU_M2_S = 95.0e-6
MU_PA_S = RHO_KG_M3 * NU_M2_S  # 0.08208 Pa s
GRAVITY_M_S2 = 9.81

OPERATING_POINTS: dict[str, dict[str, Any]] = {
    "op11": {
        "name": "fast_wheel_op11",
        "fzg_label": "OP-11",
        "omega_rad_s": 350.0,
        "v_tip_m_s": 17.50,
        "accel_g": (350.0 ** 2 * WHEEL_RADIUS_M) / GRAVITY_M_S2,  # 624.36 g
        "c0_m_s": 175.0,
        "end_time_s": 0.050,
        "ramp_s": 0.010,
        "average_from_s": 0.030,
        "save_every_s": 0.002,
        "sample_every_steps": {2.0: 50, 1.0: 100},
    },
    "op03": {
        "name": "fast_wheel_op03",
        "fzg_label": "OP-03",
        "omega_rad_s": 46.5,
        "v_tip_m_s": 2.325,
        "accel_g": (46.5 ** 2 * WHEEL_RADIUS_M) / GRAVITY_M_S2,  # 11.02 g
        "c0_m_s": 23.25,
        "end_time_s": 0.250,
        "ramp_s": 0.025,
        "average_from_s": 0.150,
        "save_every_s": 0.010,
        "sample_every_steps": {2.0: 40, 1.0: 80},
    },
}

SPACINGS_MM: tuple[float, ...] = (2.0, 1.0)
VARIANTS: tuple[str, ...] = ("locked_baseline", "no_wall_suction", "monaghan_central")


def case_id(op: str, dp_mm: float, variant: str) -> str:
    dp_tag = f"{int(round(dp_mm))}mm"
    return f"fast_wheel_{op}_{dp_tag}_{variant}"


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
                    "shape": {
                        "cylinder": {
                            "centre_m": list(WHEEL_CENTRE_M),
                            "radius_m": WHEEL_RADIUS_M,
                            "length_m": WHEEL_LENGTH_M,
                        }
                    },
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
                        "omega_rad_s": cfg["omega_rad_s"],
                        "v_tip_m_s": cfg["v_tip_m_s"],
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
    ap = argparse.ArgumentParser(description="Build Decision 0033 §7 fast-wheel SceneCase JSONs.")
    ap.add_argument("out_dir", type=pathlib.Path, help="Output directory for cases/ and manifest.json")
    args = ap.parse_args()
    manifest = build_all(args.out_dir.resolve())
    print(f"Wrote {len(manifest)} fast-wheel SceneCase JSONs to {args.out_dir / 'cases'}")


if __name__ == "__main__":
    main()
