#!/usr/bin/env python3
"""M1-083 cases (LLM-built) -> cases/.
1. box: a disk as in the splash case turning wholly under oil in a closed, full box, 4 mm, 0.5 s; every wcsph
   setting that of the 2 mm splash case (both_2mm.json of M1-073). Nothing but box size, level and missing tank differs.
2. tank: cases/hydrostatic/tank_h40.json (1.5 s) with particle_shifting = 2.0 so the three forms can be compared.
3. ring: M1-056 'new' / M1-080 ring at 2 mm (0.028 s, already has particle_shifting = 2.0)."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def box(mm, end, **wcsph):
    size = [0.24, 0.24, 0.104]
    return {"scene": {"housing": {"size_m": size},
        "bodies": [{"label": "disk", "shape": {"cylinder": {"centre_m": [0.12, 0.12, 0.052], "radius_m": 0.0805, "length_m": 0.025}}, "omega_rad_s": 104.71975511965977, "ramp_s": 0.1}],
        "fill_height_m": size[1], "spacing_m": mm / 1000, "density_kg_m3": 885.0, "sound_speed_m_s": 100.0, "clearance_spacings": 0.49, "max_particles": 10000000, "sample_every_steps": 50,
        "wcsph": {"end_time_s": end, "viscosity_pa_s": 0.103545, "damping_time_s": 0.0, "guard_interval_steps": 50, "max_neighbours": 256, "riemann_dissipation_limiter": True,
                  "density_diffusion_delta": 0.1, "particle_shifting": 2.0, "wall_pressure": "pair", "precision": "f32", "wall_dissipation_normal_only": True,
                  "density_rate_from_new_velocity": True, "wall_velocity": "extrapolated", "tensile_pressure_floor_pa": -100000.0} | wcsph}}


def tank(**wcsph):
    c = json.loads((ROOT / "cases/hydrostatic/tank_h40.json").read_text())
    c["wcsph"] = c["wcsph"] | {"particle_shifting": 2.0} | wcsph
    return c


def ring(**wcsph):
    dp = 0.002
    return {"couette": {"r_inner_m": 0.0805, "r_outer_m": round(0.0805 + 8 * dp, 6), "length_z_m": round(12 * dp, 6), "spacing_m": dp, "density_kg_m3": 885.0, "omega_rad_s": 104.71975511965977, "ramp_s": 0.0,
        "sound_speed_m_s": 100.0, "average_from_s": 0.0279, "sample_every_steps": 1000, "sample_radii_m": [round(0.0805 + 4 * dp, 6)] * 5, "profile_tolerance": 0.03, "torque_tolerance": 0.03, "max_particles": 3000000,
        "wcsph": {"viscosity_pa_s": 0.103545, "gravity_m_s2": 0.0, "damping_time_s": 0.0, "end_time_s": 0.028, "hydrostatic_init": False, "max_neighbours": 256, "riemann_dissipation_limiter": True,
                  "density_diffusion_delta": 0.1, "particle_shifting": 2.0, "wall_pressure": "pair", "wall_pressure_non_negative": True, "tensile_pressure_floor_pa": 0.0, "precision": "f32",
                  "wall_dissipation_normal_only": True} | wcsph}}


forms = [("none", {}), ("first_term", {"density_follows_shift": "first_term"}), ("both_terms", {"density_follows_shift": "both_terms"})]
cases = {"box_noshift": box(4, 0.5, particle_shifting=0.0)}
for name, extra in forms:
    cases[f"box_{name}"] = box(4, 0.5, **extra)
    cases[f"tank_{name}"] = tank(**extra)
    cases[f"ring_{name}"] = ring(**extra)

(HERE / "cases").mkdir(exist_ok=True)
for name, c in cases.items():
    (HERE / "cases" / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n")
