#!/usr/bin/env python3
"""Added after the reading, no role in the words of RULES.md: is the spread real, where is it, and does the solver's own density know of it? density.py RAW_OF_M1_081 RAW_OF_M1_085_LONG -> density.json. LLM-built."""
import json, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.spatial import cKDTree
from split import F

raw81, raw85 = (pathlib.Path(a) for a in sys.argv[1:3])
DP, C = 0.002, np.array([0.134, 0.1384, 0.052])
PLACES = dict(entry_side=((0.006, 0.054), (0.006, 0.05), (0.006, 0.098)), under_the_disk=((0.10, 0.168), (0.006, 0.034), (0.006, 0.098)), before_the_tank=((0.2, 0.256), (0.006, 0.05), (0.006, 0.098)),
              behind_the_tank=((0.35, 0.386), (0.006, 0.05), (0.006, 0.098)), low_6_to_20_mm=((0.006, 0.256), (0.006, 0.02), (0.006, 0.098)), high_36_to_50_mm=((0.006, 0.054), (0.036, 0.05), (0.006, 0.098)))
r4 = lambda v: float(f"{v:.4g}")


def look(k):
    f = raw81 / f"both_2mm/state_{k:03}.bin" if k <= 60 else raw85 / f"state_{k:03}.bin"
    t, a = F.state(f)
    x, out, tree = a[:, :3], dict(t_s=r4(t), particles_in_the_run=len(a)), cKDTree(a[:, :3])
    for n, box in PLACES.items():
        lo, hi = np.array(box).T
        m = ((x >= lo) & (x < hi)).all(1)
        out[n] = dict(count_over_rest=r4(m.sum() * DP**3 / np.prod(hi - lo)), solver_density_over_rest=r4(1 + a[m, 6].mean() / (F.RHO0 * F.C0**2)))
    for n, lo, hi in (("entry_side_inside", np.array([0.012, 0.012, 0.012]), np.array([0.05, 0.05, 0.092])), ("before_the_tank_inside", np.array([0.206, 0.012, 0.012]), np.array([0.25, 0.044, 0.092]))):
        q = np.random.default_rng(1).uniform(lo, hi, (20000, 3))                         # chance points, clear of walls and surface
        d = tree.query(q, 60)[0]
        s = F.shape(d / (1.5 * DP)).sum(1) / F.lattice()
        m = np.flatnonzero(((x >= lo) & (x < hi)).all(1))
        near = tree.query(x[m], 2)[0][:, 1] / DP
        out[n] = dict(kernel_sum_at_chance_points_mean=r4(s.mean()), p1_10_50_90=[r4(v) for v in np.percentile(s, (1, 10, 50, 90))], largest_empty_distance_spacings=r4(d[:, 0].max() / DP), nearest_neighbour_spacings_p10_50_90=[r4(v) for v in np.percentile(near, (10, 50, 90))])
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(look, (0, 20, 40, 60, 80, 100, 107, 120, 140, 160, 180, 200)))
    (pathlib.Path(__file__).parent / "density.json").write_text(json.dumps(dict(note="LLM-built. Added after the reading; no role in the words. 2 mm, M1-081 to 0.30 s, then M1-085.", states=rows), indent=1) + "\n")
    for r in rows:
        print(r["t_s"], r["particles_in_the_run"], {k: (v["count_over_rest"], v["solver_density_over_rest"]) for k, v in r.items() if k in PLACES}, r["before_the_tank_inside"])
