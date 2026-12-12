#!/usr/bin/env python3
"""M1-052 cases (LLM-built). Usage: make_cases.py
Jet: the M1-047 jet with a longer column (2.9 instead of 1.2 m) and a tank so large that the splash never reaches its far ends in 0.96 s; plate distance, axis, speed, spacing and all solver options as there.
Gear: the M1-038 cases base and wallnn, each with `wall_density_prescribed_velocity` on."""
import copy, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DX, DY, END = 1.7, 3.6, 0.96        # plate and column end move by DX, axis by DY; tank 3.31 x 12 m


def put(name, case): (HERE / "cases" / f"{name}.json").write_text(json.dumps(case, indent=1) + "\n")


def load(p): return json.loads((HERE.parent / p).read_text())


for new, old in (("jet_off", "base"), ("jet_on", "walldens")):
    c = load(f"M1-047/jet/cases/{old}.json")
    d, r = c["dam_break"], lambda v: round(v, 9)
    d["tank_size_m"] = [r(d["tank_size_m"][0] + DX), r(d["tank_size_m"][1] + 2 * DY)]
    d["column_m"][0] = r(d["column_m"][0] + DX)
    d["column_origin_m"][1] = r(d["column_origin_m"][1] + DY)
    for p in d["probes"]: p["x_m"], p["y_m"] = r(p["x_m"] + DX), r(p["y_m"] + DY)
    d["frame_times_s"] = []
    d["wcsph"]["end_time_s"] = END
    put(new, c)
for new, old in (("gear_on", "base"), ("gear_on+wallnn", "wallnn")):
    c = copy.deepcopy(load(f"M1-038/cases/{old}.json"))
    c["gear_sump"]["wcsph"]["wall_density_prescribed_velocity"] = True
    put(new, c)
put("gear_base", load("M1-038/cases/base.json"))  # unchanged, for the repeat of a piece
