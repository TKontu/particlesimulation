#!/usr/bin/env python3
"""M1-043: the two proposed corrections tried on one saved state (LLM-built; decides nothing). Usage: trial.py <pair_t*.bin> -> trial.json
1 wall: the density equation uses the real wall velocity, so term e ghost is not there.
2 shift: the density gets the continuity sum of the shift, sum_j V_j (dr_i - dr_j).e (-dW) (wall particles do not move), so term d is cancelled to first order.
One step only: the rates say how the gap moves at that moment, not where the flow settles."""
import json, sys
from pathlib import Path
import numpy as np
import offline as O, state as S

a, b, one, t, dt = O.read_pair(sys.argv[1])
move = b[:, :3] - a[:, :3]
move[:, 2] -= O.NZ * O.DP * np.rint(move[:, 2] / (O.NZ * O.DP))


def corrected():
    """-> State, the shift term by offline.py and its correction, 1/s"""
    s, q = O.rates(a[:, :3], a[:, 3:6], a[:, 6], b[:, 3:6], dt)
    n, f = len(s.x), ~s.wall
    shift = np.vstack([(move - dt * b[:, 3:6])[s.ids], np.zeros((n - s.nf, 3))])
    g = -S.dkernel(s.r, O.H) * np.einsum("ij,ij->i", shift[s.i] - shift[s.j], s.e)
    W = S.kernel(s.r, O.H)
    full = O.DP ** 3 * (S.alpha(O.H) + np.bincount(s.i, W, n) + np.bincount(s.j[f], W[f], n))[:s.nf]
    return s, q["d"], (np.bincount(s.i, s.vol[s.j] * g, n) + np.bincount(s.j[f], (s.vol[s.i] * g)[f], n))[:s.nf] / dt, full


def entry(d, corr): return {"n": len(d), "shift_term": d.mean(), "shift_correction": corr.mean(), "rms_shift_term": np.sqrt((d ** 2).mean()), "rms_left_after_correction": np.sqrt(((d + corr) ** 2).mean())}


res = {}
s, d, corr, full = corrected()
gap = np.log(s.rho / S.RHO) - np.log(full / 1.0031410828249108)      # lattice sum from runs.json
own = one[s.ids] / dt
for k, m in O.regions(s).items():
    if k not in ("0", "1", "far"): continue
    tot = own[m].sum(1)
    res[k] = entry(d[m], corr[m]) | {"gap_rate_now": tot.mean(), "with_wall_correction": (tot - own[m, 4]).mean(), "with_both": (tot - own[m, 4] + corr[m]).mean(),
                      "gap_mean": gap[m].mean(), "gap_sd": gap[m].std(), "gap_sd_as_pressure_pa": gap[m].std() * S.RHO * S.C0 ** 2, "gap_mean_as_pressure_pa": gap[m].mean() * S.RHO * S.C0 ** 2, "pressure_mean_pa": s.p[m].mean()}
# the free surface of the jet 180-220 mm from the wall: the same code with the region moved there and no wall particles
S.LX, O.LAYERS = S.LX - 0.15, 0
s, d, corr, full = corrected()
dist, y = S.LX - s.x[:s.nf, 0], np.abs(s.x[:s.nf, 1] - S.AXIS)
m = (full < 0.95) & (dist > 0.03) & (dist < 0.07) & (y > 0.04)
res["free_surface"] = entry(d[m], corr[m]) | {"mean_kernel_sum": full[m].mean()}
O_ = {k: {i: (float(f"{v:.4g}") if isinstance(v, (float, np.floating)) else v) for i, v in r.items()} for k, r in res.items()}
Path(__file__).with_name("trial.json").write_text(json.dumps({"made_by": "LLM-built (R25/A23)", "t_s": round(t, 5), "unit": "1/s, + = the gap opens", "regions": O_}, indent=1) + "\n")
print(json.dumps(O_, indent=1))
