#!/usr/bin/env python3
"""M1-052: how liquid gets past the plate in the jet (LLM-built). Chosen AFTER the counts were read; changes no word of summary.json.
posthoc.py <out_dir> -> posthoc.json. Looks at each particle at its first saved time (1 ms) beyond the plate, and at the liquid of the first two spacings 0.1-0.35 m from the axis at 0.96 s."""
import json, sys
from pathlib import Path
import numpy as np

HERE, DP, LX, AXIS = Path(__file__).resolve().parent, 0.005, 3.31, 6.0
pct = lambda a, n=3: [round(float(v), n) for v in np.percentile(a, [0, 10, 50, 90, 100])]
res = {}
for c in ("jet_off", "jet_on"):
    d = Path(sys.argv[1]) / f"runs/jet_{c}_full"
    a = np.loadtxt(d / "beyond.csv", delimiter=",", skiprows=1)
    f = a[np.unique(a[:, 1], return_index=True)[1]]          # rows are ordered by time, so this is each id's first row
    s = np.fromfile(d / "state_t0.960.bin", "<f4")[2:].reshape(-1, 7).astype(float)
    gap, y = LX - s[:, 0], np.abs(s[:, 1] - AXIS)
    z = (y > 0.1) & (y < 0.35)
    layer = lambda lo, hi: z & (gap >= lo * DP) & (gap < hi * DP)
    count = lambda lo, hi: round(float(layer(lo, hi).sum() / (2 * 0.25 / DP * 10 * (hi - lo))), 3)
    res[c] = {"particles": len(f), "first_ms": int(f[:, 0].min()), "speed_into_the_plate_m_s_p0_10_50_90_100": pct(f[:, 5]), "speed_along_the_plate_m_s": pct(np.abs(f[:, 6])),
              "density_over_rest_minus_1": pct(f[:, 8] / 997.0 - 1, 5), "distance_from_axis_mm": pct(1e3 * np.abs(f[:, 3] - AXIS), 0),
              "share_with_density_at_or_below_rest": round(float((f[:, 8] <= 997.0).mean()), 3),
              "slow_liquid_0.96s_particles_per_lattice_site": {"beyond_plate": int((z & (gap < 0)).sum()), "0-1_spacings": count(0, 1), "1-2_spacings": count(1, 2), "2-4_spacings": count(2, 4), "4-8_spacings": count(4, 8)},
              "median_speed_along_plate_m_s": {"0-1_spacings": round(float(np.median(np.abs(s[layer(0, 1), 4]))), 3), "4-8_spacings": round(float(np.median(np.abs(s[layer(4, 8), 4]))), 3)}}
(HERE / "posthoc.json").write_text(json.dumps({"made_by": "LLM-built (R25/A29); chosen after the counts were read; changes no word", "runs": res}, indent=1) + "\n")
print(json.dumps(res, indent=1))
