#!/usr/bin/env python3
"""M1-047: which particles go beyond the wall in the jet, where and for how long (LLM-built). Chosen AFTER walls.csv was read; changes no word of summary.json.
posthoc.py <out_dir> <raw M1-043 base dir> -> posthoc.json"""
import json, sys
from pathlib import Path
import numpy as np

HERE, res = Path(__file__).resolve().parent, {}
for c, d in (("base", Path(sys.argv[2])), ("walldens", Path(sys.argv[1]) / "walldens")):
    seen, rows, by50 = {}, [], {}
    for f in sorted(d.glob("track_t*.bin")):
        q, t = np.fromfile(f, "<f4")[1:].reshape(-1, 15)[:, :7].astype(float), float(f.stem[7:])
        k = np.flatnonzero((q[:, 0] > 1.61) | (q[:, 0] < 0) | (q[:, 1] < 0) | (q[:, 1] > 4.8))
        b = f"{0.05 * int(t / 0.05 + 1e-6):.2f}"
        by50[b] = max(by50.get(b, 0), len(k))
        for i in k:
            seen.setdefault(int(i), []).append(t)
            rows.append([1e3 * (q[i, 0] - 1.61), 1e3 * abs(q[i, 1] - 2.4), np.hypot(q[i, 3], q[i, 4])])
        last = set(k.tolist())
    r = np.array(rows)
    res[c] = {"different_particles": len(seen), "back_inside_at_the_end": len(set(seen) - last), "longest_time_beyond_ms": max(len(v) for v in seen.values()), "most_at_once_by_50_ms_from": by50,
              "depth_mm_median_max": [round(float(np.median(r[:, 0])), 2), round(float(r[:, 0].max()), 2)], "distance_from_the_jet_axis_mm_min_max": [round(float(r[:, 1].min())), round(float(r[:, 1].max()))],
              "speed_m_s_median_max": [round(float(np.median(r[:, 2])), 2), round(float(r[:, 2].max()), 2)]}
(HERE / "posthoc.json").write_text(json.dumps({"made_by": "LLM-built (R25/A27); chosen after the counts were read; changes no word", "runs": res}, indent=1) + "\n")
print(json.dumps(res, indent=1))
