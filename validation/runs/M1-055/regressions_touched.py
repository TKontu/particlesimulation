#!/usr/bin/env python3
"""M1-055: does the distance act in the regression flows at all? (LLM-built, chosen after they were read.) regressions_touched.py <raw M1-047 reg/after> <reg_dir> <name> -> regressions/touched_<name>.json
Counts the physical fields of each record (no clock, memory, revision, path or option) that differ between the M1-047 option alone and with the distance."""
import json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
SKIP = re.compile(r"revision|wall_time|elapsed|performance|memory|bytes|unix|per_second|path|ghost_within|fnv|wall_model|stages|layout|list")
def flat(x, at=""):
    if isinstance(x, dict): return {k: v for n, y in x.items() for k, v in flat(y, f"{at}.{n}").items()}
    if isinstance(x, list): return {k: v for n, y in enumerate(x) for k, v in flat(y, f"{at}[{n}]").items()}
    return {at: x}
a, b, res = Path(sys.argv[1]), Path(sys.argv[2]), {"made_by": "LLM-built (R25/A33)"}
for n in ("hydrostatic", "couette", "tank_q55", "tank_flood"):
    x, y = (flat(json.loads((p / f"{n}.json").read_text())) for p in (a, b))
    k = [q for q in x.keys() | y.keys() if not SKIP.search(q)]
    d = sorted(q for q in k if x.get(q) != y.get(q))
    res[n] = {"fields": len(k), "differ": len(d), "first": d[:5], "any_difference": bool(d)}
(HERE / f"regressions/touched_{sys.argv[3]}.json").write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
