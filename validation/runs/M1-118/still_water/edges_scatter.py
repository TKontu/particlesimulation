#!/usr/bin/env python3
"""Where the pressure of rest_edges_4mm scatters: at the box or in the open bath, beside rest_4mm (M1-118). Host only. LLM-built (R26/A66), not expert-reviewed.

usage: edges_scatter.py REST_EDGES_FOLDER REST_FOLDER      two run folders of the small set, already judged (folder watch)

The scatter is that of the judge (validation/runs/M1-109/analyse.py, sump_false_pressure_stats): pressure less the hydrostatic one, over the sump
(x 12-250, y 8-52 mm), all states from 10 to 50 ms in one pool. Here each particle of that pool also gets a place, by what lies within the reach of
the sums (3 spacings): the box under the oil, the housing, or neither. The box is absent in rest_4mm; there the same places are counted without it."""
import pathlib, sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "metrics/small_set"))
import judges

DP = 0.004
LO, HI = np.array([0.092, 0.016, 0.020]), np.array([0.172, 0.040, 0.084])                     # make_file_cases.py, rest_edges_4mm
HOUSING = np.array([0.394, 0.266, 0.104])
PLACES = ["box face", "box edge", "box corner", "housing", "open bath"]


def place(x):
    """0-2: within 3 spacings of the box, beside a face, an edge or a corner; 3: of a wall of the housing only; 4: of neither."""
    out = np.maximum(np.maximum(LO - x, x - HI), 0)
    box = np.linalg.norm(out, axis=1) < 3 * DP
    housing = np.minimum(x, HOUSING - x).min(1) < 3 * DP
    return np.where(box, np.maximum((out > 0).sum(1), 1) - 1, np.where(housing, 3, 4))


def pool(folder):
    m, rows = judges.m109(), []
    for p in sorted((folder / "watch").glob("state_*.bin")):
        t, a = m.read_state(p)
        if 0.01 - 1e-6 <= t <= 0.05 + 1e-6:
            x = a[:, :3]
            s = (x[:, 1] > 0.008) & (x[:, 1] < 0.052) & (x[:, 0] > 0.012) & (x[:, 0] < 0.250)
            f = a[s, 6] - m.RHO0 * m.G * np.maximum(0.0, m.FILL_Y - x[s, 1])
            rows.append(np.column_stack([np.full(s.sum(), t), f, place(x[s]), 1000 * np.linalg.norm(a[s, 3:6], axis=1), x[s]]))
    assert abs(np.concatenate(rows)[:, 1].std() - m.sump_false_pressure_stats(folder / "watch", t_lo=0.01, t_hi=0.05)[1]) < 1e-9
    return np.concatenate(rows)


def main(edges, rest):
    for name, folder in (("rest_edges_4mm", edges), ("rest_4mm", rest)):
        q = pool(pathlib.Path(folder))
        f, where, mean = q[:, 1], q[:, 2], q[:, 1].mean()
        print(f"{name}: scatter {f.std():.2f} Pa, mean {mean:.2f} Pa, {len(q)} particles in {len(set(q[:, 0]))} states")
        print("  place       share of particles   scatter about the common mean   mean [Pa]   share of the squares   largest |false p|   fastest [mm/s]")
        for k, label in enumerate(PLACES):
            s = where == k
            if s.any():
                print(f"  {label:11s} {100 * s.mean():8.1f} % {np.sqrt(((f[s] - mean) ** 2).mean()):22.2f} Pa {f[s].mean():22.2f} {100 * ((f[s] - mean) ** 2).sum() / ((f - mean) ** 2).sum():15.1f} % {abs(f[s]).max():18.0f} Pa {q[s, 3].max():14.1f}")
        far = where >= 3
        print(f"  without all that lies within 3 spacings of the box: {f[far].std():.2f} Pa; only that: {f[~far].std():.2f} Pa")
        print("  over time [ms: all, at the box, elsewhere]:", "; ".join(f"{1000 * t:.0f}: {f[a].std():.0f}, {f[a & ~far].std():.0f}, {f[a & far].std():.0f}" for t in sorted(set(q[:, 0])) for a in [q[:, 0] == t]))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
