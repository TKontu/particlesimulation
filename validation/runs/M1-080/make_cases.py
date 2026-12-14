#!/usr/bin/env python3
"""M1-080 cases (LLM-built): every case is a committed one; `map` adds wcsph.exact_wall_map and nothing else. Usage: make_cases.py
tank: cases/hydrostatic/tank_h40.json. ring: the M1-056 ring "new" (its make_cases.py; written out here because those files were never committed). jet: M1-052."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def block(c): return (c if "wcsph" in c else next(iter(c.values())))["wcsph"]


def ring(mm):
    dp = mm / 1000
    return {"couette": {"r_inner_m": 0.0805, "r_outer_m": round(0.0805 + 8 * dp, 6), "length_z_m": round(12 * dp, 6), "spacing_m": dp, "density_kg_m3": 885.0, "omega_rad_s": 104.71975511965977, "ramp_s": 0.0,
        "sound_speed_m_s": 100.0, "average_from_s": 0.0279, "sample_every_steps": 1000, "sample_radii_m": [round(0.0805 + 4 * dp, 6)] * 5, "profile_tolerance": 0.03, "torque_tolerance": 0.03, "max_particles": 3000000,
        "wcsph": {"viscosity_pa_s": 0.103545, "gravity_m_s2": 0.0, "damping_time_s": 0.0, "end_time_s": 0.028, "hydrostatic_init": False, "max_neighbours": 256, "riemann_dissipation_limiter": True,
                  "density_diffusion_delta": 0.1, "particle_shifting": 2.0, "wall_pressure": "pair", "wall_pressure_non_negative": True, "tensile_pressure_floor_pa": 0.0, "precision": "f32",
                  "wall_dissipation_normal_only": True}}}


load = lambda p: json.loads((ROOT / p).read_text())
cases = {"tank": load("cases/hydrostatic/tank_h40.json"), "ring_4mm": ring(4), "ring_2mm": ring(2), "jet_on": load("validation/runs/M1-052/cases/jet_on.json"), "jet_off": load("validation/runs/M1-052/cases/jet_off.json")}
(HERE / "cases").mkdir(exist_ok=True)
for name, c in cases.items():
    for kind in ("walls", "map"):
        if kind == "walls" and name.startswith("jet"): continue          # committed under M1-052
        if kind == "map": block(c)["exact_wall_map"] = True
        (HERE / "cases" / f"{name}_{kind}.json").write_text(json.dumps(c, indent=1) + "\n")
