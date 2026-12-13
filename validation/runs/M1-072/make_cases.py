#!/usr/bin/env python3
"""Cases of M1-072 (RULES.md): the M1-065 cases with both floors off plus `no_shift_at_walls`, with and without `wall_no_penetration`, and nothing else;
and the 2 mm case of M1-068 with the option, for the replay. LLM-built.
usage: make_cases.py M1_065_CASES M1_068_CASES OUT_DIR   (outputs of the make_cases.py of those items)"""
import json, pathlib, sys

s65, s68, out = map(pathlib.Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)


def write(src, name, **options):
    c = json.loads(src.read_text())
    w = c["scene"]["wcsph"]
    assert w["density_rate_from_new_velocity"] and w["particle_shifting"] > 0
    assert not {"density_reset_interval_steps", "wall_pressure_non_negative", "tensile_pressure_floor_pa", *options} & set(w)
    c["scene"]["wcsph"] = w | options
    (out / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n")


for size in ("4mm", "2mm"):
    write(s65 / f"both_off_{size}.json", f"noshift_{size}", no_shift_at_walls=True)
    write(s65 / f"both_off_{size}.json", f"noshift_nopen_{size}", no_shift_at_walls=True, wall_no_penetration=True)
write(s68 / "thin_2mm.json", "replay_thin_2mm", no_shift_at_walls=True)
