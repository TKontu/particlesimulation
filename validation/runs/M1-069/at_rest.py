#!/usr/bin/env python3
"""Added after the splash run: which oil at rest (first state) already lies in the zone of the rule, and at which wall. at_rest.py RAW_OF_M1_065 -> at_rest.json. LLM-built."""
import json, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

raw, here = pathlib.Path(sys.argv[1]), pathlib.Path(__file__).resolve().parent
src = (here / "premise.py").read_text().split("\ndef look(")[0].split("raw, here =")
ns = {"__file__": str(here / "premise.py")}
exec(src[0] + "num = " + src[1].split("num = ", 1)[1], ns)                            # only the wall geometry
out = dict(note="LLM-built. Oil at rest, 4 mm splash case. A normal along the diagonal belongs to a wall particle at an outer edge, half a spacing below both faces.")
sc = json.loads((raw / "both_off_4mm/record.json").read_text())["case"]
dp = sc["spacing_m"]
(p, n, d, b), _ = ns["walls"](sc, dp)
x = np.frombuffer((raw / "both_off_4mm/state_000.bin").read_bytes(), "<f4", offset=16).reshape(-1, 7)[:, :3].astype(float)
tree = cKDTree(p)
hits = {k: [set(), set()] for k in ("housing", "disk", "tank")}
for i, j in enumerate(tree.query_ball_point(x, 1.25 * dp)):
    for q in j:
        if (x[i] - p[q]) @ n[q] < 1.5 * d[q]:
            hits[("housing", "disk", "tank")[b[q]]][int(np.abs(n[q]).max() < 0.999 and b[q] != 1)].add(i)
out["oil_particles"] = len(x)
out["in_the_zone"] = {k: dict(at_a_face=len(v[0]), only_at_a_diagonal_edge_normal=len(v[1] - v[0])) for k, v in hits.items()}
(here / "at_rest.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out))
