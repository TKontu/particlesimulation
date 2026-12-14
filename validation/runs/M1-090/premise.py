#!/usr/bin/env python3
"""Premises 1 and 3: premise.py RAW_OF_M1_081/both_2mm RAW_OF_M1_085/long -> premise.json. LLM-built."""
import json, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import drift as D

r81, r85 = (pathlib.Path(a) for a in sys.argv[1:3])
VOL = D.volumes()


def look(k):
    t, a = D.F.state(r81 / f"state_{k:03}.bin" if k <= 60 else r85 / f"state_{k:03}.bin")
    p = a[:, 6]
    m = D.members(a[:, :3])
    low = {n: dict(lowest_pa=float(p[q].min()), below_minus_50_kpa=int((p[q] < -5e4).sum()), below_minus_99_kpa=int((p[q] < -9.9e4).sum())) for n, q in (m | {"all_oil": np.ones(len(p), bool)}).items()}
    return dict(k=k, t_s=t, **D.measure(a, VOL)), low


def rate(rows, n, lo, hi, key="gap"):
    q = [r for r in rows if lo - 1e-4 <= r["t_s"] <= hi + 1e-4]
    t, y = np.array([r["t_s"] for r in q]), np.array([r[n][key] for r in q])
    s, c = np.polyfit(t, y, 1)
    e = y - s * t - c
    return dict(points=len(q), percent_per_s=100 * s, scatter_percent=100 * e.std(ddof=2), error_percent_per_s=100 * e.std(ddof=2) / np.sqrt(((t - t.mean()) ** 2).sum()))


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        got = list(pool.map(look, range(0, 201)))
    rows, low = [g[0] for g in got], [g[1] for g in got]
    win = [(0.1 * i, 0.1 * i + 0.1) for i in range(2, 10)] + [(0.3, 0.35), (0.35, 0.4), (0.3, 0.32), (0.95, 1.0), (0.3, 1.0)]
    rates = {f"{a:.2f}-{b:.2f}": {n: rate(rows, n, a, b) for n in D.SETS} for a, b in win}
    floor = {n: dict(lowest_pa=min(l[n]["lowest_pa"] for l in low), particles_below_minus_50_kpa_all_states=sum(l[n]["below_minus_50_kpa"] for l in low), particles_below_minus_99_kpa_all_states=sum(l[n]["below_minus_99_kpa"] for l in low)) for n in low[0]}
    r = lambda v: float(f"{v:.5g}") if isinstance(v, float) else {k: r(x) for k, x in v.items()} if isinstance(v, dict) else [r(x) for x in v] if isinstance(v, list) else v
    (pathlib.Path(__file__).parent / "premise.json").write_text(json.dumps(r(dict(note="LLM-built. Stored states of M1-081 and M1-085.", volumes_m3=VOL, rate_of_the_gap=rates, suction=floor, series=rows[::10])), indent=1) + "\n")
    for w, v in rates.items():
        print(w, {n: f"{q['percent_per_s']:.2f}+-{q['error_percent_per_s']:.2f} ({q['scatter_percent']:.3f})" for n, q in v.items()})
    for x in rows[::20]:
        print(round(x["t_s"], 3), {n: (round(x[n]["count"], 4), round(x[n]["carried"], 4)) for n in D.SETS})
    print(json.dumps(floor))
