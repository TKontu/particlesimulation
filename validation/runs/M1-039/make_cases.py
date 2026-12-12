#!/usr/bin/env python3
"""M1-039: the M1-030 case free_dp5_c50 with one scheme option changed at a time (LLM-built).
Usage: make_cases.py                      -> cases/{base,adami,noshift,nodelta,wallneg,nofloor,nolimiter}.json
       make_cases.py <name> <mods> [dp25] [guard03]   one follow-up case by RULES.md; <mods> = option names joined with '+'
dp25: from free_dp25_c50. guard03: guard 0.3 c0 instead of 0.2, cfl scaled by 1.3 / 1.2, so the time step stays the same."""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "M1-030" / "cases"
OPTIONS = {"base": {}, "adami": {"wall_pressure": "adami"}, "noshift": {"particle_shifting": 0.0}, "nodelta": {"density_diffusion_delta": 0.0},
           "wallneg": {"wall_pressure_non_negative": False}, "nofloor": {"tensile_pressure_floor_pa": None}, "nolimiter": {"riemann_dissipation_limiter": False}}


def make(mods, dp25=False, guard03=False):
    case = json.loads((SRC / f"free_dp{'25' if dp25 else '5'}_c50.json").read_text())
    w = case["dam_break"]["wcsph"]
    for m in mods:
        for k, v in OPTIONS[m].items():
            assert k in w and w[k] != v, k
            if v is None: del w[k]
            else: w[k] = v
    if guard03:
        assert w["speed_guard_fraction"] == 0.2
        w["cfl"] *= 1.3 / 1.2          # dt = cfl h / (c0 (1 + guard fraction))
        w["speed_guard_fraction"] = 0.3
    return case


def write(name, case): (HERE / "cases" / f"{name}.json").write_text(json.dumps(case, indent=1) + "\n")


if __name__ == "__main__":
    (HERE / "cases").mkdir(exist_ok=True)
    a = sys.argv[1:]
    if a: write(a[0], make(a[1].split("+"), "dp25" in a[2:], "guard03" in a[2:]))
    else:
        for n in OPTIONS: write(n, make([] if n == "base" else [n]))
