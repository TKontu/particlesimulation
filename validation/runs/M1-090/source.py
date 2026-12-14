#!/usr/bin/env python3
"""Added after the third run; no role in the words. Where was the thin oil at the start of a stretch? source.py WALLS.bin NAME=START,END ... -> source.json. LLM-built.
Files: full.state_*.bin or pair_*.bin (as START its first half, as END its second). G as in follow.py. `part` = what the oil from there adds to the mean G of the place at the end; the parts sum up to it.
The kernel sum S at the start says little oil around (surface, spray) or oil already thin; the two cannot be told apart by it alone."""
import json, pathlib, sys
import budget as B
import follow as Fo
import numpy as np


def end(p):
    if "pair_" not in p:
        return Fo.load(p)
    _, t, dt, _, _, b, r = B.read_pair(pathlib.Path(p))
    return b, r, t + dt


w, doc = np.fromfile(sys.argv[1], "<f8").reshape(-1, 8), {}
for q in sys.argv[2:]:
    name, files = q.split("=")
    p0, p1 = files.split(",")
    (a, ra, ta), (b, rb, tb) = Fo.load(p0), end(p1)
    (Ga, Sa), (Gb, _) = Fo.gaps(a, ra, ta, w), Fo.gaps(b, rb, tb, w)
    on, r = (ra == 0) & (rb == 0), dict(from_s=ta, to_s=tb)
    for s in ("between", "deep"):
        z = B.places(b[:, :3])[s] & on
        r[s] = dict(G_start_of_the_place=100 * float(Ga[B.places(a[:, :3])[s] & (ra == 0)].mean()), G_end=100 * float(Gb[z].mean()), came_from={})
        for n, m in (("below_50_mm", a[:, 1] < 0.05), ("50_to_78_mm_S_over_0.9", (a[:, 1] >= 0.05) & (a[:, 1] < 0.078) & (Sa >= 0.9)), ("50_to_78_mm_S_under_0.9", (a[:, 1] >= 0.05) & (a[:, 1] < 0.078) & (Sa < 0.9)), ("above_the_level_at_rest", a[:, 1] >= 0.078)):
            k = z & m
            if k.any():
                r[s]["came_from"][n] = dict(share_of_the_oil=float(k.sum() / z.sum()), G_start=100 * float(Ga[k].mean()), G_end=100 * float(Gb[k].mean()), part=100 * float(Gb[k].sum() / z.sum()))
    doc[name] = r
r4 = lambda v: float(f"{v:.4g}") if isinstance(v, float) else {k: r4(x) for k, x in v.items()} if isinstance(v, dict) else v
(pathlib.Path(__file__).parent / "source.json").write_text(json.dumps(r4(dict(note="LLM-built. Added after the third run, no role in the words. Percent.", runs=doc)), indent=1) + "\n")
print(json.dumps(r4(doc), indent=1))
