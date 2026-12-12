#!/usr/bin/env python3
"""M1-028: share of empty sensor-1 samples per probe offset. Reports nothing about pressure level. LLM-built (R25/A11).

Time is counted from the far-wall arrival of the front in M1-020 (scores.json, front), so no pressure value is used.
Usage: coverage.py
"""
import csv, gzip, json, math
from pathlib import Path

RUN = Path(__file__).resolve().parent.parent / "M1-020"
T0 = json.loads((RUN / "scores.json").read_text())["front"]["far_wall_t_star"] * math.sqrt(0.3 / 9.81)
PARTS = [(0, 5), (5, 10), (10, 20), (20, 30), (30, 50), (50, 88), (10, 88)]

with gzip.open(RUN / "probes_raw.csv.gz", "rt") as fh:
    rows = list(csv.reader(fh))
head, rows = rows[0], rows[1:]
cols = [(i, float(n[8:-5])) for i, n in enumerate(head) if n.startswith("p_s1_off")]
t = [1e3 * (float(r[0]) - T0) for r in rows]
dt = [b - a for a, b in zip(t, t[1:])]
print(f"{len(rows)} rows, {rows[0][0]} to {rows[-1][0]} s, step {min(dt):.4f}-{max(dt):.4f} ms, {len(cols)} sensor-1 offsets")
print(f"front at the far wall: {1e3 * T0:.2f} ms after release (M1-020)")
print("empty samples in %, ms after the front reaches the far wall")
print("offset mm", *(f"{a}-{b}".rjust(7) for a, b in PARTS), " first sample with fluid, ms")
for i, off in cols:
    out = []
    for a, b in PARTS:
        k = [r[i] == "" for x, r in zip(t, rows) if a <= x <= b]
        out.append(f"{100 * sum(k) / len(k):7.2f}")
    first = next((x for x, r in zip(t, rows) if r[i] != ""), None)
    print(f"{off:9.2f}", *out, "  -" if first is None else f"  {first:.2f}")
