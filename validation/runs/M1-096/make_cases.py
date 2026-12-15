#!/usr/bin/env python3
"""Generate M1-096 case files into validation/runs/M1-096/cases/. LLM-built.

1. tank_two_sided: cases/hydrostatic/tank_h40.json + density_reset_interval_steps=11, density_reset_two_sided=true.
2. ring_2mm_map_first_term_two_sided: M1-095 ring_2mm_map_first_term + density_reset_interval_steps=13, density_reset_two_sided=true.
3. fall_noshift_two_sided: M1-093 noshift + density_reset_interval_steps=35, density_reset_two_sided=true.
4. fall_shift_first_term_two_sided: M1-093 shift + density_follows_shift=first_term, density_reset_interval_steps=35, density_reset_two_sided=true.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "cases"
OUT.mkdir(exist_ok=True)

# 1. Still water (tank_h40)
tank = json.loads((ROOT / "cases/hydrostatic/tank_h40.json").read_text())
tank["wcsph"] = tank["wcsph"] | {
    "density_reset_interval_steps": 11,
    "density_reset_two_sided": True,
}
(OUT / "tank_two_sided.json").write_text(json.dumps(tank, indent=1) + "\n")

# 2. 2 mm ring (from M1-095 ring_2mm_map_first_term)
ring = json.loads((ROOT / "validation/runs/M1-095/cases/ring_2mm_map_first_term.json").read_text())
ring["couette"]["wcsph"] = ring["couette"]["wcsph"] | {
    "density_reset_interval_steps": 13,
    "density_reset_two_sided": True,
}
(OUT / "ring_2mm_map_first_term_two_sided.json").write_text(json.dumps(ring, indent=1) + "\n")

# 3 & 4. M1-093 falling-cube cases (same geometry/liquid as M1-093/make_cases.py)
# Base wcsph from M1-093 noshift/shift record (matches M1-073 both_2mm.json).
base_wcsph = {
    "end_time_s": 2.0,
    "viscosity_pa_s": 0.103545,
    "damping_time_s": 0.0,
    "guard_interval_steps": 50,
    "max_neighbours": 256,
    "riemann_dissipation_limiter": True,
    "density_diffusion_delta": 0.1,
    "wall_pressure": "pair",
    "precision": "f32",
    "wall_dissipation_normal_only": True,
    "density_rate_from_new_velocity": True,
    "wall_velocity": "extrapolated",
    "tensile_pressure_floor_pa": -100000.0,
    "density_reset_interval_steps": 35,
    "density_reset_two_sided": True,
}
fall_base = {
    "tank_size_m": [0.3, 0.3],
    "bath_depth_m": 0.064,
    "cubes": {
        "origin_m": [0.06, 0.076],
        "count": [4, 8, 2],
        "edge_spacings": 4,
        "gap_spacings": 2,
        "velocity_m_s": [1.0, -3.0],
    },
    "start_jitter_spacings": 0.02,
    "slab_layers": 12,
    "states": 400,
    "spacing_m": 0.004,
    "density_kg_m3": 885.0,
    "sound_speed_m_s": 100.0,
}

noshift = fall_base | {"wcsph": base_wcsph | {"particle_shifting": 0.0}}
(OUT / "fall_noshift_two_sided.json").write_text(json.dumps(noshift, indent=1) + "\n")

shift_ft = fall_base | {
    "wcsph": base_wcsph | {"particle_shifting": 2.0, "density_follows_shift": "first_term"}
}
(OUT / "fall_shift_first_term_two_sided.json").write_text(json.dumps(shift_ft, indent=1) + "\n")
