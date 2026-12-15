#!/usr/bin/env python3
"""M1-095 cases (LLM-built) -> cases/.
1. box_first_term_noshift_walls: M1-083 closed 4 mm box (0.50 s) with first_term + no_shift_at_walls.
2. ring_2mm_map_none: 2 mm ring (0.028 s) with exact_wall_map = true (same-binary baseline).
3. ring_2mm_map_first_term: 2 mm ring (0.028 s) with exact_wall_map = true + density_follows_shift = first_term.
4. ring_2mm_wp_first_term_noshift_walls: 2 mm ring (0.028 s) with wall particles + no_shift_at_walls + first_term."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def box(mm, end, **wcsph):
    size = [0.24, 0.24, 0.104]
    return {"scene": {"housing": {"size_m": size},
        "bodies": [{"label": "disk", "shape": {"cylinder": {"centre_m": [0.12, 0.12, 0.052], "radius_m": 0.0805, "length_m": 0.025}}, "omega_rad_s": 104.71975511965977, "ramp_s": 0.1}],
        "fill_height_m": size[1], "spacing_m": mm / 1000, "density_kg_m3": 885.0, "sound_speed_m_s": 100.0, "clearance_spacings": 0.49, "max_particles": 10000000, "sample_every_steps": 50,
        "wcsph": {"end_time_s": end, "viscosity_pa_s": 0.103545, "damping_time_s": 0.0, "guard_interval_steps": 50, "max_neighbours": 256, "riemann_dissipation_limiter": True,
                  "density_diffusion_delta": 0.1, "particle_shifting": 2.0, "wall_pressure": "pair", "precision": "f32", "wall_dissipation_normal_only": True,
                  "density_rate_from_new_velocity": True, "wall_velocity": "extrapolated", "tensile_pressure_floor_pa": -100000.0} | wcsph}}


def ring(**wcsph):
    dp = 0.002
    return {"couette": {"r_inner_m": 0.0805, "r_outer_m": round(0.0805 + 8 * dp, 6), "length_z_m": round(12 * dp, 6), "spacing_m": dp, "density_kg_m3": 885.0, "omega_rad_s": 104.71975511965977, "ramp_s": 0.0,
        "sound_speed_m_s": 100.0, "average_from_s": 0.0279, "sample_every_steps": 1000, "sample_radii_m": [round(0.0805 + 4 * dp, 6)] * 5, "profile_tolerance": 0.03, "torque_tolerance": 0.03, "max_particles": 3000000,
        "wcsph": {"viscosity_pa_s": 0.103545, "gravity_m_s2": 0.0, "damping_time_s": 0.0, "end_time_s": 0.028, "hydrostatic_init": False, "max_neighbours": 256, "riemann_dissipation_limiter": True,
                  "density_diffusion_delta": 0.1, "particle_shifting": 2.0, "wall_pressure": "pair", "wall_pressure_non_negative": True, "tensile_pressure_floor_pa": 0.0, "precision": "f32",
                  "wall_dissipation_normal_only": True} | wcsph}}


cases = {
    "box_first_term_noshift_walls": box(4, 0.5, density_follows_shift="first_term", no_shift_at_walls=True),
    "ring_2mm_map_none": ring(exact_wall_map=True),
    "ring_2mm_map_first_term": ring(exact_wall_map=True, density_follows_shift="first_term"),
    "ring_2mm_wp_first_term_noshift_walls": ring(density_follows_shift="first_term", no_shift_at_walls=True),
}

(HERE / "cases").mkdir(exist_ok=True)
for name, c in cases.items():
    (HERE / "cases" / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n")
