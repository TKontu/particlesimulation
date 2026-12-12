#!/usr/bin/env python3
"""M1-043: the M1-041 base case with one existing option changed (LLM-built). Usage: make_cases.py -> cases/*.json"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPTIONS = {"base": {}, "noshift": {"particle_shifting": 0.0}, "nodelta": {"density_diffusion_delta": 0.0}, "shepard": {"wall_velocity": "shepard"},
           "adami": {"wall_pressure": "adami"}, "noshift+nodelta": {"particle_shifting": 0.0, "density_diffusion_delta": 0.0}}
for n, o in OPTIONS.items():
    case = json.loads((HERE.parent / "M1-041/cases/base.json").read_text())
    case["dam_break"]["wcsph"] |= o
    (HERE / "cases" / f"{n}.json").write_text(json.dumps(case, indent=1) + "\n")
