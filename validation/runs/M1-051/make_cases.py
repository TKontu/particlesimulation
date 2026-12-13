#!/usr/bin/env python3
"""Cases of M1-051 (RULES.md): splash case at 4 and 2 mm, start-up in a ring, steady Couette with 6 across. LLM-built.

usage: python3 -I make_cases.py REPO_ROOT OUT_DIR [END_TIME_2MM_S]"""
import copy, json, pathlib, sys

OPT = {"riemann_dissipation_limiter": True, "density_diffusion_delta": 0.1, "particle_shifting": 2.0,
       "wall_pressure": "pair", "wall_pressure_non_negative": True, "tensile_pressure_floor_pa": 0.0, "precision": "f32"}   # M1-050
SETTINGS = {"opt": OPT,
            "opt_no_limiter": {**OPT, "riemann_dissipation_limiter": False},
            "opt_no_diffusion": {**OPT, "density_diffusion_delta": 0.0},
            "opt_no_shifting": {**OPT, "particle_shifting": 0.0},
            "opt_no_wall_floor": {**OPT, "wall_pressure_non_negative": False},
            "opt_no_tensile_floor": {**OPT, "tensile_pressure_floor_pa": None},
            "opt_f64": {**OPT, "precision": "f64"},
            "opt_wall_density": {**OPT, "wall_density_prescribed_velocity": True},
            "default": {},
            "default_limiter": {"riemann_dissipation_limiter": True},
            "default_tensile_floor": {"tensile_pressure_floor_pa": 0.0}}

if __name__ == "__main__":
    root, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    end2 = float(sys.argv[3]) if len(sys.argv) > 3 else 0.3
    for d in ("splash", "ring", "steady"):
        (out / d).mkdir(parents=True, exist_ok=True)
    write = lambda c, p: (out / p).write_text(json.dumps(c, indent=1))
    splash = json.loads((root / "cases/splash_collector/splash_collector.json").read_text())
    splash["scene"]["sample_every_steps"] = 50
    for name, s in SETTINGS.items():
        c = copy.deepcopy(splash)
        c["scene"]["wcsph"].update(s)
        c["scene"]["wcsph"]["end_time_s"] = 0.15
        write(c, f"splash/{name}_4mm.json")
        c = copy.deepcopy(c)                      # 2 mm: axis and level 2 mm higher, as in validation/runs/M1-050/make_cases.py
        sc = c["scene"]
        sc.update(spacing_m=0.002, fill_height_m=0.078, max_particles=10_000_000)
        sc["bodies"][0]["shape"]["cylinder"]["centre_m"][1] += 0.002
        sc["circulation"]["window"]["centre_m"][1] += 0.002
        sc["circulation"]["return"]["centre_m"][1] += 0.002
        sc["wcsph"]["end_time_s"] = end2
        write(c, f"splash/{name}_2mm.json")
    w = splash["scene"]["wcsph"]
    for name, s in SETTINGS.items():
        for dp in (4, 2, 1.5, 1, 0.5) if name in ("opt", "default") else (4, 2):
            h = dp / 1000
            n = max(8, round(12 / dp))
            r1 = 0.0805
            mid = r1 + n * h / 2
            write({"couette": dict(
                r_inner_m=r1, r_outer_m=r1 + n * h, length_z_m=12 * h, spacing_m=h, density_kg_m3=885.0, omega_rad_s=104.71975511965977,
                ramp_s=0.0, sound_speed_m_s=100.0, average_from_s=0.0279, sample_every_steps=1000, sample_radii_m=[mid] * 5,
                profile_tolerance=0.03, torque_tolerance=0.03, max_particles=3_000_000,
                wcsph={"viscosity_pa_s": w["viscosity_pa_s"], "gravity_m_s2": 0.0, "damping_time_s": 0.0, "end_time_s": 0.028,
                       "hydrostatic_init": False, "max_neighbours": 256, **s})}, f"ring/{name}_{dp:g}mm.json")
    steady = json.loads((root / "cases/couette/couette.json").read_text())
    for name in ("opt", "default"):
        c = copy.deepcopy(steady)
        c["couette"].update(spacing_m=0.01 / 6, length_z_m=0.02, sample_radii_m=[0.015] * 5, sample_every_steps=10)
        c["couette"]["wcsph"].update(SETTINGS[name])
        write(c, f"steady/{name}_6across.json")
