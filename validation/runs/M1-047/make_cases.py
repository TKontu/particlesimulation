#!/usr/bin/env python3
"""M1-047 cases (LLM-built): the M1-043 jet base and the M1-042 dam-break members with `wall_density_prescribed_velocity` on. Usage: make_cases.py
jet/cases/base.json is the M1-043 file; head/cases/ holds the same two jet cases, because the M1-041 code reads them beside its output."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def put(path, case): path.write_text(json.dumps(case, indent=1) + "\n")


def on(case):
    case["dam_break"]["wcsph"]["wall_density_prescribed_velocity"] = True
    return case


base = HERE.parent / "M1-043/cases/base.json"
for d in ("jet", "head"):
    put(HERE / d / "cases/base.json", json.loads(base.read_text()))
    put(HERE / d / "cases/walldens.json", on(json.loads(base.read_text())))
for n in ("nom", "p1e-6", "m2e-5"):
    put(HERE / f"dam/cases/{n}.json", on(json.loads((HERE.parent / f"M1-042/cases/{n}.json").read_text())))
