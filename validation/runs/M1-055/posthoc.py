#!/usr/bin/env python3
"""M1-055: where the gauges read more with a distance, and how full the liquid at the plate is (LLM-built). Chosen AFTER the results were read; changes no word.
posthoc.py <raw M1-052 runs> <runs> -> posthoc.json. Line gauges clamped at 0, one per 10 mm, as force per metre over the momentum flux (reading.py), 0.15-0.30 s and 0.60-0.95 s."""
import json, sys
from pathlib import Path
import numpy as np
import reading as W

HERE, res = Path(__file__).resolve().parent, {}
old, new = map(Path, sys.argv[1:3])
for c, d in (("old rule", old / "jet_jet_off_full"), ("M1-047 rule", old / "jet_jet_on_full"), ("within 1.0", new / "jet_jet_1.0_full"), ("within 1.25", new / "jet_jet_1.25_full")):
    with open(d / "p.csv") as f:
        head = f.readline().strip().split(",")
        a = np.array([[float(v) if v else 0.0 for v in l.rstrip("\n").split(",")] for l in f])
    w = [i for i, n in enumerate(head) if n.startswith("p_w")]
    y = np.array([abs(int(head[i][3:-3]) + 0.5) * 10 for i in w])                # mm from the axis
    flux = W.S.RHO * 2.8 ** 2 * 0.1
    r = {"force_over_nominal_flux_by_distance_mm": {}}
    for t0, t1 in ((0.15, 0.30), (0.60, 0.95)):
        g = np.maximum(a[(a[:, 0] >= t0) & (a[:, 0] < t1)][:, w], 0).mean(0) * 0.01 / flux
        r["force_over_nominal_flux_by_distance_mm"][f"{t0:.2f}-{t1:.2f} s"] = {f"{lo}-{hi}": round(float(g[(y >= lo) & (y < hi)].sum()), 4) for lo, hi in ((0, 50), (50, 100), (100, 200), (200, 400), (0, 400))}
    s = W.state(d / "state_t0.960.bin")
    gap, off = W.S.LX - s[:, 0], np.abs(s[:, 1] - W.S.AXIS)
    z = (off > 0.1) & (off < 0.35)
    r["beside_the_jet_at_0.96_s_particles_per_lattice_site"] = {f"{lo}-{hi}_spacings": round(float((z & (gap >= lo * 0.005) & (gap < hi * 0.005)).sum() / (2 * 0.25 / 0.005 * 10 * (hi - lo))), 3) for lo, hi in ((0, 1), (1, 2), (2, 4), (4, 8))}
    m = z & (gap >= 0) & (gap < 0.005)
    r["first_spacing_density_over_rest_minus_1_p10_50_90"] = [round(float(v), 5) for v in np.percentile(s[m, 6] / 997.0 - 1, [10, 50, 90])]
    res[c] = r
(HERE / "posthoc.json").write_text(json.dumps({"made_by": "LLM-built (R25/A33); chosen after the results were read; changes no word", "runs": res}, indent=1) + "\n")
for k, v in res.items(): print(k, json.dumps(v))
