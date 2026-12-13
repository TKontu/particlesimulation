#!/usr/bin/env python3
"""Cases of M1-073 (RULES.md): the M1-065 cases with both floors off plus no-slip and cavitation floor, and the ring of M1-056 with no-slip. LLM-built.

usage: python3 make_cases.py M1_065_CASES M1_056_CASES OUT_DIR   (outputs of validation/runs/M1-065/make_cases.py and M1-056/make_cases.py)"""
import json, pathlib, sys

splash, ring, out = map(pathlib.Path, sys.argv[1:4])
NOSLIP, FLOOR = {"wall_velocity": "extrapolated"}, {"tensile_pressure_floor_pa": -100000.0}
for name, size, extra in (("noslip", "4mm", NOSLIP), ("floor", "4mm", FLOOR), ("both", "4mm", NOSLIP | FLOOR), ("both", "2mm", NOSLIP | FLOOR)):
    c = json.loads((splash / f"both_off_{size}.json").read_text())
    w = c["scene"]["wcsph"]
    assert w["density_rate_from_new_velocity"] and w["wall_dissipation_normal_only"]
    assert not {"wall_velocity", "tensile_pressure_floor_pa", "wall_pressure_non_negative", "density_reset_interval_steps", "no_suction_below_kernel_sum", "wall_no_penetration"} & set(w)
    w.update(extra)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}_{size}.json").write_text(json.dumps(c, indent=1))
for size in ("4mm", "2mm"):
    c = json.loads((ring / f"ring/new_{size}.json").read_text())
    w = c["couette"]["wcsph"]
    assert w["wall_dissipation_normal_only"] and "wall_velocity" not in w
    w.update(NOSLIP)
    (out / "ring").mkdir(parents=True, exist_ok=True)
    (out / f"ring/noslip_{size}.json").write_text(json.dumps(c, indent=1))
