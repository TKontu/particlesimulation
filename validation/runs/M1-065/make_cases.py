#!/usr/bin/env python3
"""Cases of M1-065 (RULES.md): the M1-062 cases with the new update order switched on, and nothing else. LLM-built.

usage: python3 make_cases.py M1_062_CASES OUT_DIR   (M1_062_CASES: output of validation/runs/M1-062/make_cases.py)"""
import json, pathlib, sys

src, out = map(pathlib.Path, sys.argv[1:3])
out.mkdir(parents=True, exist_ok=True)
for name in ("base_4mm", "both_off_4mm", "tensile_off_4mm", "both_off_2mm", "base_2mm"):
    c = json.loads((src / f"{name}.json").read_text())
    assert "density_rate_from_new_velocity" not in c["scene"]["wcsph"]
    c["scene"]["wcsph"]["density_rate_from_new_velocity"] = True
    (out / f"{name}.json").write_text(json.dumps(c, indent=1))
