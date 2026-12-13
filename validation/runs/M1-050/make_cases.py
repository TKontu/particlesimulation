#!/usr/bin/env python3
"""Variants of the splash case: the opt-in scheme at 4 mm; the same with the window moved below the level, which only checks count and
return; and the geometry at 3, 2 and 1.5 mm for --init-only counts. LLM-built.

usage: python3 -I make_cases.py CASE.json OUT_DIR"""
import copy, json, pathlib, sys

OPT_IN = {"riemann_dissipation_limiter": True, "density_diffusion_delta": 0.1, "particle_shifting": 2.0,  # validation/runs/M1-045
          "wall_pressure": "pair", "wall_pressure_non_negative": True, "tensile_pressure_floor_pa": 0.0, "precision": "f32"}

base, out = json.load(open(sys.argv[1])), pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
opt = copy.deepcopy(base)
opt["scene"]["wcsph"].update(OPT_IN)
json.dump(opt, open(out / "opt_in_4mm.json", "w"), indent=1)
low = copy.deepcopy(opt)
low["scene"]["circulation"]["window"].update(centre_m=[0.264, 0.056, 0.052], half_extents_m=[0.01, 0.02])
low["scene"]["wcsph"]["end_time_s"] = 0.3
json.dump(low, open(out / "window_low_4mm.json", "w"), indent=1)
small = json.load(open(pathlib.Path(__file__).parent / "small_window.json"))   # 60 mm box with a 12 mm window below the level (tests/gpu_scene.rs)
for name, scheme in (("small_default", {}), ("small_opt_in", {**OPT_IN, "precision": "f64"})):
    s = copy.deepcopy(small)
    s["scene"]["wcsph"].update(scheme)
    json.dump(s, open(out / f"{name}.json", "w"), indent=1)
for dp in (3.0, 2.0, 1.5):
    c = copy.deepcopy(base)
    s = c["scene"]
    up = 0.002                                    # axis 136.4 -> 138.4 mm, level 76 -> 78 mm: both whole layers at these spacings
    s["spacing_m"], s["fill_height_m"], s["max_particles"] = dp / 1000, 0.078, 10_000_000
    s["bodies"][0]["shape"]["cylinder"]["centre_m"][1] += up
    s["circulation"]["window"]["centre_m"][1] += up
    s["circulation"]["return"]["centre_m"][1] += up
    s["wcsph"]["end_time_s"] = 3.0
    json.dump(c, open(out / f"m1035_{dp:g}mm.json", "w"), indent=1)
