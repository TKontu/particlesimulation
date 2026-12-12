#!/usr/bin/env python3
"""M1-041: the M1-030 case free_dp5_c50 with the wall ghost velocity or the smoothing length changed (LLM-built).
Usage: make_cases.py -> cases/{base,shepard,h12,h18}.json | make_cases.py <name> guard03 -> cases/<name>_guard03.json (repeat of a stopped run)"""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "M1-030" / "cases" / "free_dp5_c50.json"
# h18: the support 3.6 dp needs 4 wall layers, 11 slab layers (3 cells along the period) and room for about 195 neighbours.
CHANGES = {"base": ({}, {}), "shepard": ({}, {"wall_velocity": "shepard"}), "h12": ({}, {"h_ratio": 1.2}),
           "h18": ({"slab_layers": 11}, {"h_ratio": 1.8, "wall_layers": 4, "max_neighbours": 320})}


def make(name, guard03=False):
    case = json.loads(SRC.read_text())
    d, w = CHANGES[name]
    case["dam_break"] |= d
    case["dam_break"]["wcsph"] |= w
    if guard03:
        case["dam_break"]["wcsph"]["cfl"] *= 1.3 / 1.2   # dt = cfl h / (c0 (1 + guard fraction)): same time step
        case["dam_break"]["wcsph"]["speed_guard_fraction"] = 0.3
    return case


if __name__ == "__main__":
    (HERE / "cases").mkdir(exist_ok=True)
    g = "guard03" in sys.argv[2:]
    for n in [sys.argv[1]] if len(sys.argv) > 1 else CHANGES:
        (HERE / "cases" / f"{n}{'_guard03' if g else ''}.json").write_text(json.dumps(make(n, g), indent=1) + "\n")
