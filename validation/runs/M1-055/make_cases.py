#!/usr/bin/env python3
"""M1-055 cases (LLM-built): the M1-052 jet and gear cases with `wall_density_prescribed_velocity` on, plus the distance. Usage: make_cases.py"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "cases").mkdir(exist_ok=True)
for new, old in (("jet", "jet_on"), ("gear+wallnn", "gear_on+wallnn")):
    for d in (1.0, 1.25):
        c = json.loads((HERE.parent / f"M1-052/cases/{old}.json").read_text())
        (w := next(iter(c.values()))["wcsph"])["wall_density_ghost_within_spacings"] = d
        assert w["wall_density_prescribed_velocity"] and w["wall_pressure_non_negative"]
        (HERE / "cases" / f"{new}_{d}.json").write_text(json.dumps(c, indent=1) + "\n")
