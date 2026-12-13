#!/usr/bin/env python3
"""Cases of M1-078 (RULES.md): the M1-073 settings `both` plus the tension control. LLM-built.

usage: python3 make_cases.py REPO_ROOT M1_073_CASES M1_056_CASES OUT_DIR   (outputs of validation/runs/M1-073/make_cases.py and M1-056/make_cases.py)
splash/tension_{4mm,2mm}; rest/{tension,both}_4mm: the same with the disk at rest; ring/{tension,both}_{4mm,2mm}: the ring of M1-056 on the settings of the splash case;
still/tension: the committed still tank plus the option."""
import json, pathlib, sys

root, splash, old, out = map(pathlib.Path, sys.argv[1:5])
ON = {"tension_control": True}
load = lambda p: json.loads(p.read_text())


def write(case, name):
    p = out / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(case, indent=1))


for size in ("4mm", "2mm"):
    c = load(splash / f"both_{size}.json")
    both = c["scene"]["wcsph"]
    assert both["wall_velocity"] == "extrapolated" and both["tensile_pressure_floor_pa"] == -1e5 and both["density_rate_from_new_velocity"] and "wall_pressure_non_negative" not in both
    terms = {k: v for k, v in both.items() if k not in ("end_time_s", "guard_interval_steps")}
    c["scene"]["wcsph"] = both | ON
    write(c, f"splash/tension_{size}")
    for name, extra in (("both", {}), ("tension", ON)):
        r = load(old / f"ring/new_{size}.json")
        w = r["couette"]["wcsph"]
        for k in ("wall_pressure_non_negative", "tensile_pressure_floor_pa"):               # both floors at 0 there: no suction at all, nothing to switch
            del w[k]
        w.update(terms | extra)
        write(r, f"ring/{name}_{size}")
        if size == "4mm":
            q = load(splash / "both_4mm.json")
            for k in ("omega_rad_s", "ramp_s"):
                del q["scene"]["bodies"][0][k]
            q["scene"]["wcsph"].update(extra)
            write(q, f"rest/{name}_4mm")
c = load(root / "cases/hydrostatic/tank_h40.json")
c["wcsph"].update(ON)
write(c, "still/tension")
