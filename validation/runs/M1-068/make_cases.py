#!/usr/bin/env python3
"""Cases of M1-068 (RULES.md): the M1-065 cases with both floors off, plus no suction below a kernel sum of 0.56, and nothing else. LLM-built.

usage: python3 make_cases.py M1_065_CASES OUT_DIR   (M1_065_CASES: output of validation/runs/M1-065/make_cases.py)"""
import json, pathlib, sys

src, out = map(pathlib.Path, sys.argv[1:3])
out.mkdir(parents=True, exist_ok=True)
for size in ("4mm", "2mm"):
    c = json.loads((src / f"both_off_{size}.json").read_text())
    w = c["scene"]["wcsph"]
    assert w["density_rate_from_new_velocity"] and not {"density_reset_interval_steps", "wall_pressure_non_negative", "tensile_pressure_floor_pa"} & set(w)
    w["no_suction_below_kernel_sum"] = 0.56
    (out / f"thin_{size}.json").write_text(json.dumps(c, indent=1))
