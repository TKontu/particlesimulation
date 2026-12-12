#!/usr/bin/env python3
"""M1-038 cases: cases/gear_sump/gear_sump_long_dp1.json with only the named solver options changed. usage: make_cases.py"""
import copy, json
from pathlib import Path
here = Path(__file__).resolve().parent
base = json.loads((here / "../../../cases/gear_sump/gear_sump_long_dp1.json").read_text())
NN, FL, SH = {"wall_pressure_non_negative": True}, {"tensile_pressure_floor_pa": 0.0}, {"particle_shifting": 2.0}
CASES = {
    "base": {}, "wallnn": NN, "floor0": FL, "adami": {"wall_pressure": "adami"}, "shift": SH,
    "shepard": {"wall_velocity": "shepard"}, "f64": {"precision": "f64"},
    "floor0_nb384": {**FL, "max_neighbours": 384},  # departure 1 in DEPARTURES.md
    "wallnn+floor0": {**NN, **FL}, "wallnn+floor0+shift": {**NN, **FL, **SH},
}
(here / "cases").mkdir(exist_ok=True)
for n, o in CASES.items():
    c = copy.deepcopy(base)
    c["gear_sump"]["wcsph"].update(o)
    (here / "cases" / f"{n}.json").write_text(json.dumps(c, indent=1) + "\n")
