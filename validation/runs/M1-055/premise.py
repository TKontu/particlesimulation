#!/usr/bin/env python3
"""M1-055 premise check on saved states, before any code (LLM-built). premise.py <raw M1-052 runs/jet_jet_on_full> <raw M1-047 full/walldens> -> premise.json
Would the rule "pair closer than one spacing and still closing" touch liquid in its normal place, and the particles that entered before they crossed? Nothing is written to the raw directories.
Wall particles of the plate: half a spacing behind it, on the lattice (j + 1/2) dp in y and z. Closing: (u_i - v_w).e > 0, e from the liquid to the wall particle (kernels/wcsph.cu), v_w = 0."""
import json, sys
from pathlib import Path
import numpy as np

HERE, DP, H, C0 = Path(__file__).resolve().parent, 0.005, 0.0075, 50.0
ALPHA = 21 / (16 * np.pi * H ** 3)


def pairs(s, lx):
    """Per particle: nearest wall particle over dp, number of pairs the rule touches, the extra density rate it adds and the rate of all wall pairs by the M1-047 rule, 1/s over rest."""
    off = np.array([(a, b, c) for a in range(3) for b in range(-3, 4) for c in range(-3, 4)], float)
    cell = np.floor(s[:, 1:3] / DP) + 0.5
    w = np.empty((len(s), len(off), 3))
    w[:, :, 0] = lx + (off[:, 0] + 0.5) * DP
    w[:, :, 1:] = (cell[:, None] + off[None, :, 1:]) * DP
    d = w - s[:, None, :3]
    r = np.linalg.norm(d, axis=2)
    un = np.einsum("ijk,ik->ij", d, s[:, 3:6]) / r
    q = r / H
    g = np.where(q < 2, ALPHA / H * 5 * q * np.maximum(1 - q / 2, 0) ** 3, 0)
    near = (r < DP) & (un > 0)
    rate = DP ** 3 * un * g      # v_w: V (u_L - 0)(-dW); the ghost velocity gives twice this
    return r.min(1) / DP, near.sum(1), (rate * near).sum(1), rate.sum(1)


def state(f, cols, head):
    s = np.fromfile(f, "<f4")[head:].reshape(-1, cols)[:, :7].astype(float)
    if cols == 15: s[:, 6] += 997.0
    return s


r3 = lambda v: round(float(v), 4)
pct = lambda a: [r3(v) for v in np.percentile(a, [0, 10, 50, 90, 100])] if len(a) else None
long, old = map(Path, sys.argv[1:3])
res = {"made_by": "LLM-built (R25/A33); no solver run, saved states only"}

# 1. liquid near the plate that is not beyond it, under the jet and beside it, 0.20-0.96 s
for name, lo, hi in (("under_the_jet_0-50mm", 0, 0.05), ("beside_the_jet_100-350mm", 0.1, 0.35)):
    rows = {k: [] for k in ("0-0.2", "0.2-0.4", "0.4-0.6", "0.6-1.0")}
    for f in sorted(long.glob("state_t*.bin")):
        if float(f.stem[7:]) < 0.2: continue
        s = state(f, 7, 2)
        y = np.abs(s[:, 1] - 6.0)
        s = s[(y >= lo) & (y < hi) & (s[:, 0] > 3.31 - DP) & (s[:, 0] <= 3.31)]
        near, n, extra, all_ = pairs(s, 3.31)
        gap = (3.31 - s[:, 0]) / DP
        for k in rows:
            a, b = map(float, k.split("-"))
            m = (gap >= a) & (gap < b)
            rows[k].append(np.c_[n[m] > 0, near[m], extra[m], np.abs(all_[m])])
    res[name] = {k: {"particles_over_all_states": len(v), "share_touched": r3(v[:, 0].mean()) if len(v) else None, "nearest_wall_particle_over_dp": pct(v[:, 1]),
                     "extra_density_rate_over_the_v_w_rate": r3(v[:, 2].sum() / v[:, 3].sum()) if len(v) else None} for k, v in ((k, np.concatenate(v)) for k, v in rows.items())}

# 2. who entered: the last saved states before the first time beyond the plate
b = np.loadtxt(long / "beyond.csv", delimiter=",", skiprows=1)
b = b[b[:, 2] > 3.31]
first = b[np.unique(b[:, 1], return_index=True)[1]]
before = []
for t, i in first[:, :2].astype(int):
    k = 10 * ((t - 1) // 10)
    s = state(long / f"state_t{k / 1e3:.3f}.bin", 7, 2)[i:i + 1]
    near, n, extra, all_ = pairs(s, 3.31)
    before.append([t - k, (3.31 - s[0, 0]) / DP, n[0], extra[0]])
a = np.array(before)
res["entered_long_jet"] = {"particles": len(a), "state_is_ms_before": pct(a[:, 0]), "gap_over_dp_then": pct(a[:, 1]), "share_touched_then": r3((a[:, 2] > 0).mean()),
                           "share_touched_by_ms_before": {f"{l}-{h}": [int(((a[:, 0] >= l) & (a[:, 0] <= h)).sum()), r3((a[(a[:, 0] >= l) & (a[:, 0] <= h), 2] > 0).mean())] for l, h in ((1, 3), (4, 6), (7, 10))}}

# 3. the same in the short M1-047 jet, saved every 1 ms: how long is a particle touched before it crosses, and how much density would that add
T = [state(old / f"track_t{k / 1e3:.3f}.bin", 15, 1) for k in range(321)]
x = np.stack([s[:, 0] for s in T])
ids = np.flatnonzero((x > 1.61).any(0))
ms, dens, real = [], [], []
for i in ids:
    k = int(np.argmax(x[:, i] > 1.61))
    _, n, extra, _ = pairs(np.stack([T[j][i] for j in range(k)]), 1.61)
    m = 0
    while m < k and n[k - 1 - m] > 0: m += 1
    ms.append(m); dens.append(1e-3 * extra[k - m:k].sum()); real.append(T[k][i, 6] / 997.0 - 1)
speed = np.array([T[int(np.argmax(x[:, i] > 1.61))][i, 3] for i in ids])
stop = np.array(dens) * C0 ** 2   # p / rho of the added density, against u^2 / 2
res["entered_short_jet"] = {"particles": len(ids), "ms_touched_without_a_break_before_crossing": pct(ms), "touched_before_crossing": int((np.array(ms) > 0).sum()),
                            "density_the_rule_adds_on_the_way_over_rest": pct(dens), "density_at_crossing_over_rest_minus_1": pct(real), "normal_speed_at_crossing_m_s": pct(speed),
                            "added_pressure_over_dynamic_pressure_of_the_normal_speed": pct(stop / (0.5 * np.maximum(speed, 1e-3) ** 2))}
(HERE / "premise.json").write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
