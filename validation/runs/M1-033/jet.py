#!/usr/bin/env python3
"""Diagnostic outside the rules, written after the first Cd values: jet.py RAW_DIR -> jet.json.
Jet width (liquid volume / height / depth) and mean speed over free-fall speed sqrt(2 g (h - y)), 12 to 20 mm below the floor's top
face, from the three mid-run frames. Free-streamline theory: width 0.616 a (a little less after the fall), speed ratio 1."""
import json, pathlib, sys
import numpy as np

A, W = 0.020, 0.100
raw, out = pathlib.Path(sys.argv[1]), {}
for n in (5, 10, 20, 40):
    dp = A / n
    rows = []
    for f in ("frame_1_q1", "frame_2_mid", "frame_3_q3"):
        p = raw / f"frames_drain_n{n:02d}" / f"{f}.csv"
        if not p.exists():
            continue
        a = np.loadtxt(p, delimiter=",", skiprows=2)
        h = float((a[:, 2] > 0).sum() * dp ** 3 / (W * 10 * dp))
        b = a[(a[:, 2] < -0.012) & (a[:, 2] >= -0.020)]
        rows.append(dict(head_over_a=round(h / A, 2), width_over_a=round(float(len(b) * dp ** 3 / (0.008 * 10 * dp) / A), 3),
                         speed_over_free_fall=round(float(np.mean(b[:, 4] / np.sqrt(2 * 9.81 * (h - b[:, 2])))), 3)))
    if rows:
        out[str(n)] = rows
(pathlib.Path(__file__).parent / "jet.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out))
