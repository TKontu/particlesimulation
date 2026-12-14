#!/usr/bin/env python3
"""make_cases.py both_2mm.json SPACING_M OUT_DIR -> shift.json, noshift.json. Liquid and settings are those of the splash case; what differs is listed in RULES.md. LLM-built."""
import json, pathlib, sys

src, dp, out = json.loads(pathlib.Path(sys.argv[1]).read_text())["scene"], float(sys.argv[2]), pathlib.Path(sys.argv[3])
w = dict(src["wcsph"], end_time_s=2.0)
case = dict(tank_size_m=[0.3, 0.3], bath_depth_m=0.064, cubes=dict(origin_m=[0.06, 0.076], count=[4, 8, 2], edge_spacings=4, gap_spacings=2, velocity_m_s=[1.0, -3.0]),
            start_jitter_spacings=0.02, slab_layers=12, states=400,
            spacing_m=dp, density_kg_m3=src["density_kg_m3"], sound_speed_m_s=src["sound_speed_m_s"], wcsph=w)
out.mkdir(parents=True, exist_ok=True)
for name, s in (("shift", w["particle_shifting"]), ("noshift", 0.0)):
    (out / f"{name}.json").write_text(json.dumps(case | dict(wcsph=dict(w, particle_shifting=s)), indent=1) + "\n")
