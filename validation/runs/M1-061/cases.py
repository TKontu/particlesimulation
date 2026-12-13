#!/usr/bin/env python3
"""The cases of RULES.md, made from cases/. LLM-built (M1-061). Usage: cases.py OUT_DIR [END_TIME AVERAGE_FROM]   (the times of the two compared Couette runs, default as in the case)"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "validation/metrics/scheme_change"))
from run_set import OPTIONS, make_cases

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
times = [float(x) for x in sys.argv[2:4]] or [0.3, 0.2]
LIMITER = {**OPTIONS, "riemann_dissipation_limiter": True}


def write(name, case):
    (out / f"{name}.case.json").write_text(json.dumps(case, indent=1) + "\n")


def couette(dp, lz, every, end, start):
    c = make_cases(LIMITER, "dp5_c80", 1, None, False)["couette"]
    c["couette"].update(spacing_m=dp, length_z_m=lz, sample_every_steps=every, average_from_s=start)
    c["couette"]["wcsph"]["end_time_s"] = end
    return c


write("couette_050_6mm", couette(0.0005, 0.006, 50, 0.3, 0.2))     # the M1-054 run again
write("couette_050", couette(0.0005, 0.005, 50, *times))
write("couette_025", couette(0.00025, 0.005, 200, *times))         # dt is a quarter: samples at the same times
step = couette(0.00025, 0.005, 100, 0.0021, 0.0014)                # step time and memory only
step["couette"]["ramp_s"] = 0.001
write("steptime_025", step)
write("tank_default", make_cases(OPTIONS, "dp5_c80", 1, None, False)["tank_flood"])
write("tank_LSF", make_cases({**LIMITER, "particle_shifting": 2.0, "tensile_pressure_floor_pa": 0.0}, "dp5_c80", 1, None, False)["tank_flood"])
